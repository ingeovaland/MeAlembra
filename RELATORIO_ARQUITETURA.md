# Relatório técnico — MeAlembra

## 1. Objetivo e visão geral

MeAlembra é uma aplicação web para guardar tarefas/lembretes e notas. A implementação atual é um monólito simples: o mesmo serviço FastAPI serve os ficheiros da interface e disponibiliza a API HTTP. Em produção, esse serviço usa PostgreSQL no Supabase; o Supabase também fornece autenticação, isolamento por utilizador e a infraestrutura de Cron/Edge Function para notificações push.

```text
Navegador / PWA
  ├─ HTML, CSS e JavaScript servidos pelo FastAPI
  ├─ Supabase Auth (criar conta, entrar, sessão)
  └─ pedidos HTTPS com access token ───────────┐
                                                v
                                      FastAPI no Render
                                      ├─ valida token no Supabase Auth
                                      ├─ aplica user_id validado
                                      └─ PostgreSQL Supabase
                                                 ^
Supabase Cron (cada minuto) -> Edge Function -> Web Push -> Service Worker
```

## 2. Componentes e tecnologias

| Camada | Tecnologia/ficheiros | Responsabilidade |
| --- | --- | --- |
| Interface | `frontend/index.html`, `style.css`, `app.js` | Formulários, navegação, temas, apresentação dos lembretes, chamadas à API e interface de autenticação. |
| Aplicação/API | FastAPI e Pydantic em `backend/main.py` | Serve a página, valida dados de entrada e expõe operações HTTP. |
| Persistência local | SQLite em `backend/database.py` | Modo de desenvolvimento sem Supabase; ficheiro por omissão `backend/assistant.db`. |
| Persistência de produção | PostgreSQL/Supabase em `backend/postgres_database.py` | Dados persistentes e operações filtradas pelo identificador da conta. Ligação via `DATABASE_URL` e psycopg. |
| Identidade e autorização | Supabase Auth | Conta por email/palavra-passe. O backend valida o Bearer token em `/auth/v1/user`. |
| Push | Web Push, VAPID, Supabase Edge Function (`send-due-push`) | Entrega notificações ao navegador/dispositivo inscrito. |
| Agendamento de push | `pg_cron`, `pg_net`, função SQL e Vault | Chama a Edge Function a cada minuto com segredo de Cron. |
| PWA | `manifest.webmanifest`, `service-worker.js`, ícone SVG | Instalação no ecrã principal, cache limitada ao shell, receção e clique de notificações push. |
| Empacotamento/deploy | `Dockerfile`, `render.yaml`; também existe `railway.json` | Imagem Python 3.12 e execução de Uvicorn. O blueprint documentado é Render; Railway está preparado como alternativa. |

## 3. Como a aplicação executa

1. O container instala `backend/requirements.txt`, copia backend e frontend e inicia `uvicorn main:app` na porta indicada por `PORT` (8000 como fallback).
2. No arranque, o lifespan do FastAPI verifica, em produção, se `SUPABASE_URL` e `SUPABASE_PUBLISHABLE_KEY` estão definidas e chama `init_db()`.
3. A escolha de base de dados acontece ao importar o módulo: se existir `DATABASE_URL`, usa PostgreSQL; caso contrário, usa SQLite. No modo local sem Auth, o backend associa os pedidos a uma identidade de desenvolvimento `local`. Esse modo não oferece contas multiutilizador.
4. O browser carrega a configuração em `/auth/config`. Com credenciais Supabase, `app.js` importa `supabase-js` e cria/recupera a sessão. O utilizador pode criar conta, entrar e sair. Sem Supabase em desenvolvimento, usa modo local.
5. Os pedidos privados passam por middleware. Em produção, o middleware exige `Authorization: Bearer <token>` e consulta Supabase Auth. Só depois de receber o ID validado coloca `user_id` no pedido. Rotas privadas dependem desse ID.
6. FastAPI valida corpos com modelos Pydantic, chama as funções de persistência e devolve JSON. A própria origem serve HTML/CSS/JS e API, evitando uma API pública separada para a interface.

## 4. Dados e regras de persistência

O esquema tem cinco grupos principais:

- **notes**: título e conteúdo das notas.
- **reminders**: título, descrição, data/hora, estado (`pending`/`completed`), recorrência (`none`, `daily`, `weekly`), intervalo e fim opcional.
- **notifications**: configuração de aviso ligada a um lembrete, tipo (`interval` ou `specific_time`), intervalo, hora, próxima execução e estado ativo.
- **notification_events**: eventos de aviso local apresentados pela interface.
- **push_subscriptions**: endpoint e JSON de subscrição Web Push por dispositivo.

No modo de produção, a migração `001_initial_schema.sql` cria as tabelas base; `002_user_accounts.sql` acrescenta `user_id`, chaves/relações compostas e políticas RLS. A API filtra as operações pelo `user_id` validado. As políticas RLS também restringem operações feitas com o papel autenticado via Data API. A Edge Function usa service role apenas no servidor para consultar os avisos devidos e as subscrições; não deve ser exposta no frontend.

As chaves estrangeiras fazem apagar notificações/eventos dependentes em cascata quando se apaga o lembrete. A migração de contas não atribui automaticamente registos antigos sem `user_id`: eles ficam inacessíveis às novas contas e precisam de associação manual se forem dados a preservar.

## 5. Recursos disponíveis e respetivo fluxo

### Tarefas e notas

A API oferece CRUD de notas e lembretes. Para lembretes existem ainda operações de concluir e reagendar. A conclusão de uma série recorrente calcula a ocorrência seguinte enquanto estiver dentro da data final; caso contrário, marca como concluída. Ao criar lembrete, o backend também cria uma notificação padrão por intervalo de 15 minutos, inicialmente marcada para a hora do lembrete.

O formulário visível da interface cria lembretes sem recorrência (`none`). Embora o modelo/API e a base suportem `daily`/`weekly`, o formulário atual não configura esses campos. A UI apresenta pendentes e concluídas e mostra mensagens toast para ações.

### Contas

O ecrã inicial exige sessão para revelar a app e carregar os lembretes. O commit mais recente também condicionou a ativação do push a uma sessão autenticada. Em produção, token ausente/expirado resulta em 401; falha de ligação ao Auth resulta em 503. Os dados são segregados pelo ID da conta, não por um ID fornecido pelo browser.

### Notificações e Web Push

Ao tocar no sino, o frontend pede permissão ao browser, regista o service worker, obtém a chave VAPID pública, cria/recupera a subscrição e envia-a a `POST /push/subscribe`. A subscrição fica associada ao utilizador.

No servidor, `pg_cron` chama `net.http_post` uma vez por minuto. A função SQL `claim_due_notifications()` bloqueia linhas concorrentes com `FOR UPDATE SKIP LOCKED`, seleciona notificações ativas vencidas e avança o próximo envio. A Edge Function verifica `x-cron-secret`, usa a chave service role, associa cada lembrete apenas às subscrições do mesmo `user_id` e envia payload Web Push assinado com VAPID. Subscrições expiradas (410/Gone) são removidas. O service worker apresenta a notificação e, ao clicar, abre ou foca a app.

O backend mantém também uma implementação local de eventos de notificação, com APScheduler a verificar a cada cinco segundos. Esse scheduler só é iniciado sem `DATABASE_URL`; em produção o envio push é tratado pelo Cron do Supabase, independentemente do ciclo de vida do container.

### PWA, temas e secções

O manifest define nome, ícone, orientação e modo standalone. O service worker guarda apenas os recursos estáticos principais e nunca cacheia respostas privadas de notas/lembretes. Há quatro temas (bege, rosa, azul e cinzento), guardados em `localStorage` do browser.

Calendário e estatísticas estão identificados na navegação, mas o conteúdo atual informa que será disponibilizado futuramente. A secção de tarefas regulares também mostra uma mensagem de sugestão; não há implementação de deteção/criação automática de tarefas regulares no código atual.

## 6. Endpoints principais

| Método e rota | Uso |
| --- | --- |
| `GET /`, `GET /health`, `GET /auth/config`, `GET /push/public-key` | Página, health check e configuração pública necessária ao cliente. |
| `GET/POST /notes`, `PUT/DELETE /notes/{id}` | Consultar, criar, editar e apagar notas. |
| `GET/POST /reminders`, `PUT/DELETE /reminders/{id}` | Consultar, criar, editar e apagar lembretes. |
| `PATCH /reminders/{id}/reschedule`, `PATCH /reminders/{id}/complete` | Reagendar ou concluir. |
| `GET/POST /reminders/{id}/notifications`, `PATCH/DELETE /notifications/{id}` | Consultar e gerir configurações de notificação. |
| `POST /notification-events/consume` | Consumir eventos da implementação local. |
| `POST/DELETE /push/subscribe` | Registar/remover subscrição Web Push do utilizador atual. |

Em desenvolvimento, FastAPI também disponibiliza a documentação interativa em `/docs`.

## 7. Deploy e HTTPS

O caminho de produção documentado é:

1. Criar projeto Supabase e executar, por ordem, as duas migrações SQL.
2. Ativar autenticação por email e definir o domínio público HTTPS em `Site URL` e nos redirects permitidos.
3. Configurar segredos da Edge Function (`MEALEMBRA_VAPID_KEYS`, `MEALEMBRA_VAPID_SUBJECT`, `MEALEMBRA_CRON_SECRET`), guardar URL e segredo no Vault, publicar `send-due-push` e aplicar `push-cron-setup.sql`.
4. Criar serviço Render a partir do `render.yaml`, que usa Docker, região Frankfurt, plano Free e health check em `/health`.
5. Configurar no Render `DATABASE_URL` (PostgreSQL com SSL), `MEALEMBRA_ENV=production`, `MEALEMBRA_VAPID_PUBLIC_KEY`, `SUPABASE_URL` e `SUPABASE_PUBLISHABLE_KEY`; depois fazer deploy.
6. O Render fornece domínio HTTPS ao serviço. O backend tem de receber esse domínio também na configuração de URLs do Supabase Auth. Testar `/health`, registo/login e subscrição push num browser compatível.

O plano Free descrito no README pode suspender o serviço após inatividade e causar demora no primeiro pedido. O repositório documenta o processo de deploy, mas não contém prova de que os segredos, migrations, Edge Function, Cron ou serviço remoto estejam efetivamente configurados; não é possível inferir daí o URL ativo ou confirmar a disponibilidade pública.

## 8. Evolução pelos commits

| Commit | Alteração relevante |
| --- | --- |
| `0ea8783` — documentação inicial | README e changelog iniciais. |
| `2cdfc01` — estrutura backend/frontend | Primeira base FastAPI, SQLite, scheduler e interface inicial. |
| `3798f40` — ligação da criação de tarefas à API | Interface passa a persistir tarefas no FastAPI e inclui feedback toast. |
| `ab5b188` — Supabase e Web Push | PostgreSQL, migrações, Docker/deploy, PWA, push, Cron e preparação de configuração de produção. |
| `f72101f` — contas individuais | Supabase Auth, `user_id`, RLS, filtros por utilizador e ecrã de conta. |
| `b7b7d14` — sessão obrigatória para lembretes | UI bloqueia lembretes até autenticação e só permite subscrição push autenticada. |

## 9. Configuração e segurança operacional

`SUPABASE_PUBLISHABLE_KEY` é pública e pode ser entregue ao browser. `DATABASE_URL`, chave service role, segredo de Cron e chave VAPID privada devem permanecer em variáveis/segredos do serviço, nunca no frontend ou no Git. CORS permite por omissão apenas origens locais de desenvolvimento; na mesma origem de produção não é necessário abrir CORS para o domínio da própria app.

O sistema depende de o operador executar as migrações e configurar corretamente Auth, Vault, Edge Function, Cron e variáveis de ambiente. O endpoint `/health` confirma que o processo responde e reporta o tipo de armazenamento pelo ambiente; não valida a entrega de push nem a configuração completa de Auth.

## 10. Referências no repositório

Este relatório foi elaborado a partir do código atual e dos seis commits existentes em `main`, incluindo `backend/main.py`, módulos de base de dados, `backend/scheduler.py`, `frontend/app.js`, `frontend/service-worker.js`, `supabase/migrations/`, `supabase/functions/send-due-push/index.ts`, `supabase/push-cron-setup.sql`, `Dockerfile`, `render.yaml` e `supabase/README.md`.
