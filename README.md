# MeAlembra

Aplicação web pessoal para tarefas, notas e lembretes. A API é FastAPI; localmente usa SQLite. Em produção usa PostgreSQL no Supabase, com Web Push enviado por uma Supabase Edge Function agendada.

## Desenvolvimento local

Abra dois terminais PowerShell na pasta do projeto.

### API

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m uvicorn main:app --reload
```

A API e a interface ficam em `http://127.0.0.1:8000`; documentação em `/docs` e estado em `/health`.

### Desenvolvimento da interface separado (opcional)

```powershell
cd frontend
python -m http.server 5500
```

Abra `http://127.0.0.1:5500`. O uso local suporta lembretes enquanto a aplicação está aberta. Web Push de produção requer HTTPS, Supabase PostgreSQL, VAPID e a Edge Function configurada.

## Produção

O caminho de produção usa:

- PostgreSQL, Vault, Cron e Edge Function do Supabase.
- Um serviço Docker com HTTPS para a API FastAPI e a interface. O Supabase não hospeda diretamente o servidor Python.
- O deploy gratuito está preparado como Blueprint do Render em `render.yaml`; o serviço adormece após 15 minutos sem tráfego e pode demorar cerca de um minuto a arrancar novamente.
- PWA instalado no ecrã principal do iPhone; não é uma aplicação publicada na App Store.

Siga o guia completo em [`supabase/README.md`](supabase/README.md). O esquema SQL está em [`supabase/migrations/001_initial_schema.sql`](supabase/migrations/001_initial_schema.sql), e a função de envio está em [`supabase/functions/send-due-push/index.ts`](supabase/functions/send-due-push/index.ts).

Variáveis essenciais do serviço FastAPI:

- `DATABASE_URL`: conexão PostgreSQL privada do Supabase, com SSL.
- `MEALEMBRA_ENV=production`.
- `MEALEMBRA_API_TOKEN`: palavra-passe exclusiva e longa para aceder à API.
- `MEALEMBRA_VAPID_PUBLIC_KEY`: chave pública Web Push.
- `FRONTEND_ORIGINS`: necessário apenas se frontend e API tiverem domínios diferentes.

Não coloque `DATABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, a chave privada VAPID ou `MEALEMBRA_API_TOKEN` no frontend ou no Git. A base SQLite local é ignorada pelo Git e não é copiada automaticamente para o Supabase.

No iPhone, use Safari em iOS/iPadOS 16.4 ou posterior, abra o endereço HTTPS, escolha **Partilhar > Adicionar ao ecrã principal**, abra a aplicação instalada e toque no sino para autorizar o push.
