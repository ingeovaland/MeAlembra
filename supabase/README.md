# Supabase, contas e Web Push

O Supabase guarda dados e executa o Cron e a Edge Function que enviam Web Push. A API FastAPI continua num serviço HTTPS separado, configurado pelo render.yaml.

## 1. Esquema e isolamento por conta

No SQL Editor do projeto, execute uma vez cada ficheiro, por ordem:

1. migrations/001_initial_schema.sql — tabelas iniciais e worker Cron.
2. migrations/002_user_accounts.sql — user_id, políticas RLS e relações entre dados do mesmo utilizador.

O segundo script deixa linhas existentes sem user_id invisíveis para contas autenticadas. Se houver dados antigos que devam ser preservados, associe-os manualmente à conta correta antes de permitir acesso.

## 2. Supabase Auth

Ative o fornecedor Email em Authentication > Sign In / Providers. Em Authentication > URL Configuration, defina como Site URL o domínio HTTPS do Render, por exemplo https://mealembra-api.onrender.com, e adicione-o à lista de URLs de redirecionamento. Se a confirmação de email estiver ativa, o utilizador confirma o endereço antes do primeiro login.

No Render, configure estas variáveis:

- SUPABASE_URL: URL pública do projeto, https://PROJECT_REF.supabase.co.
- SUPABASE_PUBLISHABLE_KEY: chave publishable do projeto; é pública e protegida pelas regras RLS.
- DATABASE_URL: URL PostgreSQL privada, preferencialmente pooler Session, com SSL.
- MEALEMBRA_ENV=production.
- MEALEMBRA_VAPID_PUBLIC_KEY.

A API valida cada access token consultando Supabase Auth e usa o ID validado em todas as consultas. Não coloque uma chave Supabase secret/service-role, DATABASE_URL, VAPID privado ou palavra-passe de base de dados no frontend.

## 3. Web Push

Mantenha MEALEMBRA_VAPID_KEYS, MEALEMBRA_VAPID_SUBJECT e MEALEMBRA_CRON_SECRET nos secrets das Edge Functions. SUPABASE_URL e as chaves secret/service-role já são disponibilizadas pelo ambiente Supabase. Guarde em Vault o URL completo da função e o mesmo segredo de Cron, conforme push-cron-setup.sql.

Após aplicar a migração de contas, publique novamente send-due-push para usar o novo user_id retornado pelo claim_due_notifications() e enviar cada lembrete apenas às subscrições da conta correspondente. Mantenha a verificação JWT da função desligada; o código valida x-cron-secret.

O Cron verifica lembretes a cada minuto. O iPhone requer iOS/iPadOS 16.4 ou posterior e a app instalada no ecrã principal; o utilizador deve tocar no sino para subscrever o dispositivo.

## 4. Publicação

O render.yaml configura um serviço Docker gratuito em Frankfurt. O plano Free adormece após 15 minutos sem pedidos, pelo que a primeira abertura pode demorar. Configure no Render as variáveis acima e faça novo deploy depois de aplicar a migração e publicar a função.
