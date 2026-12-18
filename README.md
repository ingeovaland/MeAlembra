# MeAlembra

Aplicação web para tarefas e lembretes. Em produção usa FastAPI, PostgreSQL no Supabase, contas individuais pelo Supabase Auth e Web Push enviado por uma Edge Function.

## Desenvolvimento local

    cd backend
    python -m venv .venv
    .\.venv\Scripts\Activate.ps1
    pip install -r requirements.txt
    python -m uvicorn main:app --reload

A API e a interface ficam em http://127.0.0.1:8000; documentação em /docs e estado em /health. Sem Supabase Auth configurado, o modo local usa uma identidade de desenvolvimento única; não é multiutilizador.

## Produção

O caminho de produção usa PostgreSQL, Vault, Cron e Edge Functions do Supabase, além de um serviço Docker HTTPS no Render. O Blueprint gratuito está em render.yaml; o serviço pode adormecer depois de 15 minutos sem tráfego.

Siga supabase/README.md. A base inicial está em supabase/migrations/001_initial_schema.sql; para contas e isolamento de dados, execute também supabase/migrations/002_user_accounts.sql.

Configure no Render:

- DATABASE_URL: URL privada PostgreSQL do Supabase com SSL.
- MEALEMBRA_ENV=production.
- MEALEMBRA_VAPID_PUBLIC_KEY: chave pública Web Push.
- SUPABASE_URL e SUPABASE_PUBLISHABLE_KEY: configuração pública do projeto Auth.

A API valida cada token no Supabase Auth e associa cada operação ao ID da conta. As tabelas filtram por user_id; políticas RLS também isolam as contas no Data API. A chave publishable pode estar no cliente; chaves secretas, DATABASE_URL e VAPID privado nunca devem ir para o frontend ou Git.

A aplicação cria conta por email e palavra-passe. Se a confirmação por email estiver ativa, confirme o email antes do primeiro login. Em Authentication > URL Configuration, defina o domínio HTTPS do Render como Site URL e inclua-o na lista de URLs de redirecionamento.

Os registos antigos sem user_id ficam inacessíveis às novas contas; atribua-os manualmente à conta correta antes de usar esses dados, se existirem. A base SQLite local não é copiada automaticamente.

No iPhone, use Safari em iOS/iPadOS 16.4 ou posterior, escolha Partilhar > Adicionar ao ecrã principal, abra a app instalada, crie conta/inicie sessão e toque no sino para permitir o push.

<img width="471" height="1024" alt="WhatsApp Image 2026-12-18 at 15 23 47" src="https://github.com/user-attachments/assets/56b7b394-39e1-4798-9bcd-a59f72e71a1d" />
<img width="471" height="1024" alt="WhatsApp Image 2026-12-18 at 15 23 49" src="https://github.com/user-attachments/assets/a0f3e118-fbe5-476b-9dc1-266ac139cc04" />

