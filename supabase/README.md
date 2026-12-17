# Supabase e Web Push

O Supabase guarda os dados, agenda a verificação de lembretes a cada minuto e executa o worker Web Push. A API FastAPI continua a ser um serviço Python separado e precisa de uma hospedagem HTTPS com Docker; o Supabase não executa diretamente o `main.py`. Para a API, deixei um Blueprint em `render.yaml` para o plano Free do Render.

## Configuração do projeto Supabase

1. Crie um projeto Supabase e guarde a palavra-passe da base de dados.
2. No SQL Editor, execute `migrations/001_initial_schema.sql`.
3. Na página **Database > Connect**, copie a connection string do pooler (modo Session) e guarde-a como `DATABASE_URL` no serviço que vai executar a API. Use SSL. Nunca publique essa string no frontend ou no Git.
4. Instale o Supabase CLI e associe a pasta do projeto ao projeto remoto (`supabase login` e `supabase link`).
5. Gere uma chave VAPID usando a biblioteca compatível com Deno, por exemplo:

   ```sh
   deno eval 'import * as p from "jsr:@negrel/webpush@0.5.0"; const k=await p.generateVapidKeys(); console.log(JSON.stringify(await p.exportVapidKeys(k))); console.log("PUBLIC="+await p.exportApplicationServerKey(k));'
   ```

   Guarde o JSON JWK completo como segredo `MEALEMBRA_VAPID_KEYS`. Copie apenas o valor `PUBLIC=...` para `MEALEMBRA_VAPID_PUBLIC_KEY` no serviço FastAPI. Use um contacto real no formato `mailto:...` em `MEALEMBRA_VAPID_SUBJECT`. Não gere outra chave depois de subscrever dispositivos: as subscrições existentes dependem dela.

6. Crie um segredo aleatório longo e configure-o como `MEALEMBRA_CRON_SECRET` tanto nas secrets das Edge Functions como no Vault da base de dados. Configure também `MEALEMBRA_VAPID_KEYS`, `MEALEMBRA_VAPID_SUBJECT`, `SUPABASE_URL` e `SUPABASE_SERVICE_ROLE_KEY` nos secrets da função. A chave `service_role` é privada e nunca deve ir para a aplicação web.
7. Publique o worker:

   ```sh
   supabase functions deploy send-due-push --no-verify-jwt
   ```

   A função recusa pedidos sem `x-cron-secret`; não a chame com a chave pública `anon`.

8. No SQL Editor, guarde no Vault o URL completo da função e o mesmo segredo de cron. Substitua os valores antes de executar:

   ```sql
   select vault.create_secret('https://PROJECT_REF.supabase.co/functions/v1/send-due-push', 'MEALEMBRA_PUSH_FUNCTION_URL');
   select vault.create_secret('SEGREDO_ALEATORIO_LONGO', 'MEALEMBRA_CRON_SECRET');
   ```

9. Execute `push-cron-setup.sql` uma vez para verificar lembretes a cada minuto. O Cron chama `claim_due_notifications()` de forma atómica e o worker envia o push a todos os dispositivos inscritos.

## Configuração da API FastAPI

No serviço Docker que hospeda a API configure:

- `DATABASE_URL`: connection string PostgreSQL do Supabase, com SSL.
- `MEALEMBRA_ENV=production`.
- `MEALEMBRA_API_TOKEN`: palavra-passe exclusiva e longa para proteger a API.
- `MEALEMBRA_VAPID_PUBLIC_KEY`: chave pública da etapa 5.
- `FRONTEND_ORIGINS`: URL HTTPS pública da aplicação, se a interface e API forem servidas em domínios diferentes.

O `render.yaml` configura a API como serviço Docker gratuito na região Frankfurt, gera `MEALEMBRA_API_TOKEN` automaticamente e pede `DATABASE_URL` e `MEALEMBRA_VAPID_PUBLIC_KEY` como segredos no Render. Crie o serviço a partir do repositório GitHub e preencha essas duas variáveis. O `Dockerfile` serve a interface e API no mesmo domínio para evitar CORS. O Supabase hospeda a base de dados e o worker de push, mas não esta API Python.

## iPhone

Abra o domínio HTTPS no Safari do iPhone, use **Partilhar > Adicionar ao ecrã principal** e abra o ícone instalado. Toque no sino para permitir notificações e guardar a subscrição deste dispositivo. Web Push no iPhone requer iOS/iPadOS 16.4 ou posterior e a aplicação adicionada ao ecrã principal. O pedido de permissão tem de ocorrer após o toque do utilizador.

O intervalo do worker é de um minuto, por isso o envio pode chegar até cerca de um minuto depois da hora marcada, além do tempo de entrega do serviço push. O serviço Free do Render adormece depois de 15 minutos sem pedidos e pode demorar cerca de um minuto a acordar; os primeiros acessos podem ser lentos. A base Supabase e o Cron continuam separados do processo da API. O Free do Supabase pode pausar projetos pouco usados; enquanto o projeto estiver pausado, Cron e push não são garantidos. Não há migração automática dos dados que ainda estejam em `backend/assistant.db`; execute-a separadamente depois de decidir que quer copiar esses dados.
