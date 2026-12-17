from apscheduler.schedulers.background import BackgroundScheduler

from database import dispatch_due_notifications

def check_notifications():
    dispatch_due_notifications()


scheduler = BackgroundScheduler()

scheduler.add_job(
    check_notifications,
    trigger="interval",
    seconds=5,
    id="check_notifications",
    replace_existing=True,
    max_instances=1,
    coalesce=True
)


def start_scheduler():
    if not scheduler.running:
        scheduler.start()
        print("MeAlembra Scheduler iniciado!")

def stop_scheduler():
    if scheduler.running:
        scheduler.shutdown()
        print("MeAlembra Scheduler encerrado!")
