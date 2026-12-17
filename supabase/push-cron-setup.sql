-- Execute after storing both secrets in Supabase Vault and deploying the Edge Function.
-- MEALEMBRA_PUSH_FUNCTION_URL must be the full send-due-push function URL.
-- MEALEMBRA_CRON_SECRET must match the Edge Function secret of the same name.
select cron.schedule(
  'mealembra-send-due-push-every-minute',
  '* * * * *',
  $$
    select net.http_post(
      url := (select decrypted_secret from vault.decrypted_secrets where name = 'MEALEMBRA_PUSH_FUNCTION_URL'),
      headers := jsonb_build_object(
        'Content-Type', 'application/json',
        'x-cron-secret', (select decrypted_secret from vault.decrypted_secrets where name = 'MEALEMBRA_CRON_SECRET')
      ),
      body := '{}'::jsonb
    );
  $$
);
