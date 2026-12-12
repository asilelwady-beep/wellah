package com.wallah.app;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.media.AudioAttributes;
import android.media.AudioManager;
import android.media.MediaPlayer;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.util.Log;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.HashSet;
import java.util.Set;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;

public class StoreOrderAlertService extends Service {
    private static final String ORDER_CHANNEL = "store_order_alerts";
    private static final int CHIMES_PER_ALERT = 4;
    private static final long CHIME_INTERVAL_MS = 2000;
    private static final String MONITOR_CHANNEL = "store_order_monitor";
    private static final int MONITOR_NOTIFICATION = 7401;
    private static final int ORDER_NOTIFICATION = 7402;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ScheduledExecutorService network = Executors.newSingleThreadScheduledExecutor();
    private NotificationManager notifications;
    private volatile Session session;
    private boolean polling;
    private MediaPlayer chimePlayer;
    private int remainingChimes;
    private boolean chimeCycleRunning;
    private String alertTone = "clear";
    private long chimeIntervalMs = CHIME_INTERVAL_MS;
    private final Runnable nextChime = new Runnable() {
        @Override public void run() {
            if (remainingChimes == 0) {
                chimeCycleRunning = false;
                return;
            }
            remainingChimes--;
            playChime();
            main.postDelayed(this, chimeIntervalMs);
        }
    };

    private static final class Session {
        final String token;
        final Set<Long> seen = new HashSet<>();

        Session(String token, long[] baseline) {
            this.token = token;
            if (baseline != null) for (long id : baseline) seen.add(id);
        }
    }

    @Override public void onCreate() {
        super.onCreate();
        notifications = getSystemService(NotificationManager.class);
        if (Build.VERSION.SDK_INT >= 26) {
            notifications.createNotificationChannel(new NotificationChannel(
                MONITOR_CHANNEL, "متابعة طلبات المتجر", NotificationManager.IMPORTANCE_LOW));
            NotificationChannel orders = new NotificationChannel(
                ORDER_CHANNEL, "طلبات المتجر الجديدة", NotificationManager.IMPORTANCE_HIGH);
            orders.setSound(null, null);
            notifications.createNotificationChannel(orders);
        }
    }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        String token = intent == null ? null : intent.getStringExtra("token");
        if (token == null || !notifications.areNotificationsEnabled()) {
            stopSelf(startId);
            return START_NOT_STICKY;
        }
        if (session == null || !session.token.equals(token)) {
            stopChimes();
            notifications.cancel(ORDER_NOTIFICATION);
            session = new Session(token, intent.getLongArrayExtra("baseline"));
        }
        startForeground(MONITOR_NOTIFICATION, builder(MONITOR_CHANNEL)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle("ولعه للمتاجر")
            .setContentText("متابعة الطلبات الجديدة شغّالة")
            .setContentIntent(openStore())
            .setOngoing(true)
            .setPriority(Notification.PRIORITY_LOW)
            .build());
        if (!polling) {
            polling = true;
            network.scheduleWithFixedDelay(this::poll, 0, 8, TimeUnit.SECONDS);
        }
        return START_NOT_STICKY;
    }

    private void poll() {
        Session current = session;
        if (current == null) return;
        HttpURLConnection connection = null;
        try {
            connection = (HttpURLConnection) new URL("https://walla3ha.com/api/store/order-alerts").openConnection();
            connection.setInstanceFollowRedirects(false);
            connection.setConnectTimeout(7000);
            connection.setReadTimeout(7000);
            connection.setRequestProperty("Authorization", "Bearer " + current.token);
            int status = connection.getResponseCode();
            if (status == 401 || status == 403) {
                main.post(() -> { if (session == current) stopSelf(); });
                return;
            }
            if (status != 200) return;
            try (InputStream stream = connection.getInputStream(); ByteArrayOutputStream bytes = new ByteArrayOutputStream()) {
                byte[] buffer = new byte[4096];
                int count;
                while ((count = stream.read(buffer)) != -1) bytes.write(buffer, 0, count);
                JSONObject payload = new JSONObject(bytes.toString(StandardCharsets.UTF_8.name()));
                JSONArray orders = payload.getJSONArray("orders");
                int added = 0;
                String number = "";
                for (int i = 0; i < orders.length(); i++) {
                    JSONObject order = orders.getJSONObject(i);
                    if (current.seen.add(order.getLong("id"))) {
                        added++;
                        number = order.optString("order_number", "");
                    }
                }
                if (added > 0) {
                    String detail = added > 1 ? "وصلك " + added + " طلبات جديدة"
                        : number.isEmpty() ? "وصلك طلب جديد للتجهيز" : "طلب رقم " + number + " مستني التجهيز";
                    String tone = payload.optString("notification_tone");
                    JSONObject repeat = payload.optJSONObject("notification_repeat");
                    int chimes = repeat == null ? CHIMES_PER_ALERT : repeat.optInt("count", CHIMES_PER_ALERT);
                    int seconds = repeat == null ? 2 : repeat.optInt("interval_seconds", 2);
                    main.post(() -> { if (session == current) notifyOrder(detail, tone, chimes, seconds); });
                }
            }
        } catch (Exception e) {
            Log.w("StoreOrderAlertService", "Store order alert check failed");
        } finally {
            if (connection != null) connection.disconnect();
        }
    }

    private void notifyOrder(String detail, String tone, int count, int seconds) {
        if (!notifications.areNotificationsEnabled()) return;
        Notification.Builder alert = builder(ORDER_CHANNEL)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle("ولعه · طلب جديد للمتجر")
            .setContentText(detail)
            .setContentIntent(openStore())
            .setAutoCancel(true)
            .setCategory(Notification.CATEGORY_STATUS)
            .setPriority(Notification.PRIORITY_HIGH);
        notifications.notify(ORDER_NOTIFICATION, alert.build());
        alertTone = tone;
        remainingChimes += Math.max(1, Math.min(20, count));
        chimeIntervalMs = Math.max(1, Math.min(60, seconds)) * 1000L;
        if (!chimeCycleRunning) {
            chimeCycleRunning = true;
            nextChime.run();
        }
    }

    private void playChime() {
        if (!notifications.areNotificationsEnabled()) return;
        if (Build.VERSION.SDK_INT >= 26 && notifications.getNotificationChannel(ORDER_CHANNEL)
                .getImportance() < NotificationManager.IMPORTANCE_DEFAULT) return;
        if (notifications.getCurrentInterruptionFilter() != NotificationManager.INTERRUPTION_FILTER_ALL) return;
        AudioManager audio = getSystemService(AudioManager.class);
        if (audio != null && audio.getRingerMode() != AudioManager.RINGER_MODE_NORMAL) return;
        releaseChime(chimePlayer);
        AudioAttributes attributes = new AudioAttributes.Builder()
            .setUsage(AudioAttributes.USAGE_NOTIFICATION)
            .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
            .build();
        try {
            chimePlayer = MediaPlayer.create(this, toneResource(alertTone), attributes, 0);
            if (chimePlayer == null) return;
            chimePlayer.setOnCompletionListener(this::releaseChime);
            chimePlayer.setOnErrorListener((player, what, extra) -> {
                releaseChime(player);
                return true;
            });
            chimePlayer.start();
        } catch (RuntimeException e) {
            releaseChime(chimePlayer);
            Log.w("StoreOrderAlertService", "Could not play the order alert tone");
        }
    }

    private static int toneResource(String tone) {
        switch (tone) {
            case "soft": return R.raw.tone_soft;
            case "bell": return R.raw.tone_bell;
            case "rising": return R.raw.tone_rising;
            case "pulse": return R.raw.tone_pulse;
            case "bright": return R.raw.tone_bright;
            default: return R.raw.tone_clear;
        }
    }

    private void releaseChime(MediaPlayer player) {
        if (player == null || player != chimePlayer) return;
        chimePlayer = null;
        player.release();
    }

    private void stopChimes() {
        main.removeCallbacks(nextChime);
        remainingChimes = 0;
        chimeCycleRunning = false;
        releaseChime(chimePlayer);
    }

    private Notification.Builder builder(String channel) {
        return Build.VERSION.SDK_INT >= 26 ? new Notification.Builder(this, channel) : new Notification.Builder(this);
    }

    private PendingIntent openStore() {
        Intent intent = new Intent(this, MainActivity.class)
            .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        return PendingIntent.getActivity(this, 0, intent, PendingIntent.FLAG_IMMUTABLE);
    }

    @Override public IBinder onBind(Intent intent) { return null; }

    @Override public void onDestroy() {
        session = null;
        stopChimes();
        network.shutdownNow();
        notifications.cancel(ORDER_NOTIFICATION);
        super.onDestroy();
    }
}
