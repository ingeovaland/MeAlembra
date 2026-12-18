import { createClient } from "https://esm.sh/@supabase/supabase-js@2";
import * as webpush from "jsr:@negrel/webpush@0.5.0";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), {
  status,
  headers: { "content-type": "application/json" },
});

Deno.serve(async (request) => {
  const cronSecret = Deno.env.get("MEALEMBRA_CRON_SECRET");
  if (!cronSecret || request.headers.get("x-cron-secret") !== cronSecret) {
    return json({ error: "Unauthorized" }, 401);
  }

  try {
    const supabase = createClient(
      Deno.env.get("SUPABASE_URL")!,
      Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!,
      { auth: { persistSession: false, autoRefreshToken: false } },
    );
    const exportedKeys = JSON.parse(Deno.env.get("MEALEMBRA_VAPID_KEYS") ?? "null");
    const vapidKeys = await webpush.importVapidKeys(exportedKeys, { extractable: false });
    const applicationServer = await webpush.ApplicationServer.new({
      contactInformation: Deno.env.get("MEALEMBRA_VAPID_SUBJECT") ?? "mailto:admin@example.com",
      vapidKeys,
    });

    const [{ data: due, error: dueError }, { data: subscriptions, error: subError }] = await Promise.all([
      supabase.rpc("claim_due_notifications"),
      supabase.from("push_subscriptions").select("endpoint, subscription_json, user_id"),
    ]);
    if (dueError) throw dueError;
    if (subError) throw subError;

    let delivered = 0;
    let expired = 0;
    for (const reminder of due ?? []) {
      const payload = JSON.stringify({
        title: `MeAlembra: ${reminder.title}`,
        body: reminder.description || "Está na hora do seu lembrete.",
        url: "/",
        tag: `reminder-${reminder.reminder_id}`,
      });
      const userSubscriptions = (subscriptions ?? []).filter((row) => row.user_id === reminder.user_id);
      for (const row of userSubscriptions) {
        try {
          await applicationServer.subscribe(row.subscription_json).pushTextMessage(payload, {
            ttl: 60 * 60,
            urgency: webpush.Urgency.High,
          });
          delivered += 1;
        } catch (error) {
          if (error instanceof webpush.PushMessageError && error.isGone()) {
            await supabase.from("push_subscriptions").delete()
              .eq("endpoint", row.endpoint)
              .eq("user_id", reminder.user_id);
            expired += 1;
          } else {
            console.error("Push delivery failed", row.endpoint, error);
          }
        }
      }
    }
    return json({ due: due?.length ?? 0, delivered, expired });
  } catch (error) {
    console.error("Push worker failed", error);
    return json({ error: "Push worker failed" }, 500);
  }
});
