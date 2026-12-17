from contextlib import asynccontextmanager
from typing import Literal
import os
import secrets
from pathlib import Path
if os.getenv("DATABASE_URL"):
    from postgres_database import (
        init_db, get_all_notes, create_note, update_note, delete_note,
        create_reminder, get_all_reminders, update_reminder, reschedule_reminder,
        complete_reminder, delete_reminder, create_notification,
        get_notifications_by_reminder, toggle_notification, delete_notification,
        get_reminder_by_id, consume_notification_events,
        save_push_subscription, delete_push_subscription,
    )
else:
    from database import (
        init_db,
        get_all_notes,
        create_note,
        update_note,
        delete_note,
        create_reminder,
        get_all_reminders,
        update_reminder,
        reschedule_reminder,
        complete_reminder,
        delete_reminder,
        create_notification,
        get_notifications_by_reminder,
        toggle_notification,
        delete_notification,
        get_reminder_by_id,
        consume_notification_events,
        save_push_subscription, delete_push_subscription,
    )
from datetime import datetime
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from fastapi.staticfiles import StaticFiles
from scheduler import start_scheduler, stop_scheduler

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"


def local_datetime(value: datetime) -> datetime:
    """Store all reminder times as local, timezone-free values consistently."""
    if value.tzinfo is not None:
        return value.astimezone().replace(tzinfo=None)
    return value

# Criar a app
@asynccontextmanager
async def lifespan(app: FastAPI):
    if os.getenv("MEALEMBRA_ENV", "development").lower() == "production" and not os.getenv("MEALEMBRA_API_TOKEN"):
        raise RuntimeError("MEALEMBRA_API_TOKEN must be set in production")
    init_db()
    # Supabase Cron sends production Web Push independently of this API process.
    if not os.getenv("DATABASE_URL"):
        start_scheduler()
    yield
    if not os.getenv("DATABASE_URL"):
        stop_scheduler()


app = FastAPI(lifespan=lifespan)

frontend_origins = os.getenv(
    "FRONTEND_ORIGINS",
    "http://localhost:5500,http://127.0.0.1:5500"
).split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in frontend_origins if origin.strip()],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"]
)


@app.middleware("http")
async def require_api_token(request: Request, call_next):
    token = os.getenv("MEALEMBRA_API_TOKEN")
    public_paths = {
        "/", "/index.html", "/app.js", "/style.css", "/manifest.webmanifest",
        "/service-worker.js", "/assets/app-icon.svg", "/health", "/auth/token", "/push/public-key",
    }
    is_public_asset = request.url.path.startswith("/assets/")
    if token and request.method != "OPTIONS" and request.url.path not in public_paths and not is_public_asset:
        auth_header = request.headers.get("authorization", "")
        supplied = auth_header[7:] if auth_header.lower().startswith("bearer ") else ""
        if not secrets.compare_digest(supplied, token):
            return JSONResponse(
                status_code=401,
                content={"detail": "Autenticação necessária"},
                headers={"WWW-Authenticate": "Bearer"},
            )
    return await call_next(request)

#---------------------------------------------------- S2
# CLASSES DA APP 

class Note(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(max_length=10000)



class Reminder(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    reminder_datetime: datetime
    recurrence_type: Literal["none", "daily", "weekly"] = "none"
    recurrence_interval: int = Field(default=1, ge=1, le=365)
    recurrence_end: datetime | None = None


class RescheduleReminder(BaseModel):
    new_datetime: datetime


class Notification(BaseModel):
    notification_type: Literal["interval", "specific_time"] = "interval"
    interval_minutes: int | None = Field(default=15, ge=1, le=10080)
    scheduled_time: str | None = None

class NotificationStatus(BaseModel):
    is_active: bool


class TokenRequest(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class PushSubscriptionRequest(BaseModel):
    endpoint: str = Field(min_length=1, max_length=2048)
    keys: dict[str, str]

# -------------------------------------------------------------- S2

#ABAIXO SO AS ROTAS 

# GET
# a rota que leva a pagina inicial 
@app.get("/")
def home():
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/health")
def health():
    return {"status": "ok", "storage": "supabase-postgres" if os.getenv("DATABASE_URL") else "sqlite"}


@app.get("/push/public-key")
def get_push_public_key():
    key = os.getenv("MEALEMBRA_VAPID_PUBLIC_KEY")
    if not key:
        raise HTTPException(status_code=503, detail="Web Push ainda não está configurado")
    return {"public_key": key}


@app.post("/push/subscribe")
def subscribe_push(subscription: PushSubscriptionRequest):
    if not os.getenv("DATABASE_URL"):
        raise HTTPException(status_code=503, detail="Inscrições push em produção requerem Supabase PostgreSQL")
    if not subscription.keys.get("p256dh") or not subscription.keys.get("auth"):
        raise HTTPException(status_code=422, detail="Inscrição Web Push inválida")
    save_push_subscription(subscription.model_dump())
    return {"status": "subscribed"}


@app.delete("/push/subscribe")
def unsubscribe_push(subscription: PushSubscriptionRequest):
    if not os.getenv("DATABASE_URL"):
        raise HTTPException(status_code=503, detail="Inscrições push em produção requerem Supabase PostgreSQL")
    delete_push_subscription(subscription.endpoint)
    return {"status": "unsubscribed"}


@app.post("/auth/token")
def create_access_token(request: TokenRequest):
    expected = os.getenv("MEALEMBRA_API_TOKEN")
    if not expected:
        raise HTTPException(status_code=503, detail="A autenticação não está configurada")
    if not secrets.compare_digest(request.password, expected):
        raise HTTPException(status_code=401, detail="Palavra-passe incorreta")
    return {"access_token": expected, "token_type": "bearer"}

@app.get("/notes")
def get_notes():
    return get_all_notes()


@app.get("/reminders/{reminder_id}/notifications")
def get_reminder_notifications(reminder_id: int):

    notifications = get_notifications_by_reminder(reminder_id)

    if notifications is None:
        raise HTTPException(
            status_code=404,
            detail="Reminder not found"
        )

    return notifications


@app.get("/reminders")
def get_reminders():
    return get_all_reminders()


@app.post("/notification-events/consume")
def consume_due_notification_events():
    return consume_notification_events()


# POST
# rota para criar uma nota nova 
@app.post("/notes")
def create_new_note(note: Note):
    return create_note(note.title, note.content)


@app.post("/reminders")
def create_new_reminder(reminder: Reminder):

    # 1. Criar o lembrete
    reminder_id = create_reminder(
        reminder.title,
        reminder.description,
        local_datetime(reminder.reminder_datetime).isoformat(),
        reminder.recurrence_type,
        reminder.recurrence_interval,
        local_datetime(reminder.recurrence_end).isoformat()
        if reminder.recurrence_end else None
    )

    # 2. Criar automaticamente a configuração de notificação
    notification_id = create_notification(
        reminder_id,
        notification_type="interval",
        interval_minutes=15,
        next_send_at=local_datetime(reminder.reminder_datetime).isoformat()
    )

    # 3. Devolver os dados
    return {
        "message": "O lembrete foi criado, diva! Não esquece!",
        "id": reminder_id,
        "title": reminder.title,
        "description": reminder.description,
        "reminder_datetime": local_datetime(reminder.reminder_datetime).isoformat(),
        "recurrence_type": reminder.recurrence_type,
        "recurrence_interval": reminder.recurrence_interval,
        "recurrence_end": (
            local_datetime(reminder.recurrence_end).isoformat()
            if reminder.recurrence_end else None
        ),
        "notification_id": notification_id,
        "notification_interval_minutes": 15
    }


@app.post("/reminders/{reminder_id}/notifications")
def add_notification(
    reminder_id: int,
    notification: Notification
):
    # Verificar se o lembrete existe
    reminder = get_reminder_by_id(reminder_id)

    if reminder is None:
        raise HTTPException(
            status_code=404,
            detail="Lembrete não encontrado divaaaa!"
        )

    # Validar o tipo de notificação
    # Validar notificações por intervalo
    if notification.notification_type == "interval":

        if notification.interval_minutes is None or notification.interval_minutes <= 0:
            raise HTTPException(
                status_code=400,
                detail="O intervalo deve ser superior a zero!"
            )

        scheduled_time = None

    # Validar notificações por horário específico
    else:

        if notification.scheduled_time is None:
            raise HTTPException(
                status_code=400,
                detail="E a que horas vai ser isso???"
            )

        try:
            datetime.strptime(notification.scheduled_time, "%H:%M")
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail="Horário inválido! Utiliza o formato HH:MM."
            )

        scheduled_time = notification.scheduled_time

    if notification.notification_type == "specific_time":
        interval_minutes = 15

    # Criar notificação
    notification_id = create_notification(
        reminder_id,
        notification_type=notification.notification_type,
        interval_minutes=notification.interval_minutes or 15,
        scheduled_time=scheduled_time
    )

    return {
        "message": "Notification created successfully!",
        "notification_id": notification_id,
        "reminder_id": reminder_id,
        "notification_type": notification.notification_type,
        "interval_minutes": notification.interval_minutes if notification.notification_type == "interval" else None,
        "scheduled_time": scheduled_time
    }

# PUT 
# essa rota faz a att das anotacoes que ja existem
@app.put("/notes/{note_id}")
def update_existing_note(note_id: int, updated_note: Note):

    rows_updated = update_note(
        note_id,
        updated_note.title,
        updated_note.content
    )

    if rows_updated == 0:
        raise HTTPException(status_code=404, detail="A anotação não foi encontrada :/")

    return {
        "message": "Anotação atualizadíssima!!!",
        "id": note_id,
        "title": updated_note.title,
        "content": updated_note.content
    }


@app.put("/reminders/{reminder_id}")
def update_existing_reminder(
    reminder_id: int,
    updated_reminder: Reminder
):

    rows_updated = update_reminder(
        reminder_id,
        updated_reminder.title,
        updated_reminder.description,
        local_datetime(updated_reminder.reminder_datetime).isoformat(),
        updated_reminder.recurrence_type,
        updated_reminder.recurrence_interval,
        local_datetime(updated_reminder.recurrence_end).isoformat()
        if updated_reminder.recurrence_end else None
    )

    if rows_updated == 0:
        raise HTTPException(
            status_code=404,
            detail="Não achamos o lembrete em questão, divaa :("
        )

    return {
        "message": "Lembrete atualizadooo com maestria!!",
        "id": reminder_id
    }

# DELETE

@app.delete("/notes/{note_id}")
def delete_existing_note(note_id: int):

    rows_deleted = delete_note(note_id)

    if rows_deleted == 0:
        raise HTTPException(status_code=404, detail="Xiiii, não encontramos isso ai não")

    return {
   
       "message": "Lembrete excluído com sucesso!",
        "id": note_id
    }
@app.delete("/reminders/{reminder_id}")
def delete_existing_reminder(reminder_id: int):

    rows_deleted = delete_reminder(reminder_id)

    if rows_deleted == 0:
        raise HTTPException(
            status_code=404,
            detail="Menina, não encontrei esse lembrete!"
        )

    return {
        "message": "Lembrete eliminado com sucesso divaaa!",
        "id": reminder_id
    }

@app.delete("/notifications/{notification_id}")
def delete_existing_notification(notification_id: int):

    rows_deleted = delete_notification(notification_id)

    if rows_deleted == 0:
        raise HTTPException(
            status_code=404,
            detail="Notificação não encontrada!"
        )

    return {
        "message": "Notificação eliminada com sucesso!"
    }


# PATCH 

@app.patch("/reminders/{reminder_id}/reschedule")
def reschedule_existing_reminder(
    reminder_id: int,
    reschedule_data: RescheduleReminder
):

    rows_updated = reschedule_reminder(
        reminder_id,
        local_datetime(reschedule_data.new_datetime).isoformat()
    )

    if rows_updated == 0:
        raise HTTPException(
            status_code=404,
            detail="Reminder not found"
        )

    return {
        "message": "Vamos deixar pra depois! Mas, abre o olho divaaa!!!!!",
        "id": reminder_id,
        "new_datetime": local_datetime(reschedule_data.new_datetime).isoformat(),
        "status": "pending"
    }




@app.patch("/reminders/{reminder_id}/complete")
def complete_existing_reminder(reminder_id: int):

    rows_updated = complete_reminder(reminder_id)

    if rows_updated == 0:
        raise HTTPException(
            status_code=404,
            detail="Menina, não encontrei o lembrete!"
        )

    reminder = get_reminder_by_id(reminder_id)
    return {
        "message": "Lembrete completadooooo uhuulll!",
        "id": reminder_id,
        "status": reminder["status"],
        "next_reminder_datetime": reminder["reminder_datetime"] if reminder["status"] == "pending" else None
    }




@app.patch("/notifications/{notification_id}")
def update_notification_status(
    notification_id: int,
    notification_status: NotificationStatus
):

    rows_updated = toggle_notification(
        notification_id,
        int(notification_status.is_active)
    )

    if rows_updated == 0:
        raise HTTPException(
            status_code=404,
            detail="Notification not found"
        )

    return {
        "message": "Notification status updated!",
        "id": notification_id,
        "is_active": notification_status.is_active
    }


app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")

