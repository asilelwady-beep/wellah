package com.wallah.app;

import android.app.KeyguardManager;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.media.AudioAttributes;
import android.media.RingtoneManager;
import android.net.Uri;
import android.os.Build;
import android.os.PowerManager;
import androidx.core.app.NotificationCompat;
import androidx.core.content.FileProvider;
import com.google.firebase.messaging.FirebaseMessagingService;
import com.google.firebase.messaging.RemoteMessage;
import java.io.File;
import java.io.FileOutputStream;
import java.io.FilterInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.Map;

public final class ChatMessagingService extends FirebaseMessagingService {
    static final String OPEN_CHAT = "com.wallah.app.OPEN_CHAT";
    static final String CHAT_ORDER = "chat_order";
    static volatile boolean foreground;

    static boolean supportedRole() {
        return "customer".equals(BuildConfig.FLAVOR) || "driver".equals(BuildConfig.FLAVOR);
    }

    static SharedPreferences preferences(Context context) {
        return context.getSharedPreferences("chat_notifications", MODE_PRIVATE);
    }

    @Override public void onMessageReceived(RemoteMessage message) {
        Map<String, String> data = message.getData();
        String binding = data.get("binding");
        if (!supportedRole() || !"order-chat".equals(data.get("type"))
            || !BuildConfig.FLAVOR.equals(data.get("role")) || binding == null
            || !binding.equals(preferences(this).getString("binding", ""))) return;
        PowerManager power = getSystemService(PowerManager.class);
        KeyguardManager keyguard = getSystemService(KeyguardManager.class);
        if (foreground && power != null && power.isInteractive()
            && keyguard != null && !keyguard.isKeyguardLocked()) return;
        String order = data.get("order");
        String id = data.get("message");
        if (order == null || !order.matches("[1-9][0-9]{0,17}") || id == null
            || !id.matches("[1-9][0-9]{0,17}")) return;

        NotificationManager manager = getSystemService(NotificationManager.class);
        if (manager == null || !manager.areNotificationsEnabled()) return;

        String tone = data.get("tone");
        if (tone == null || (!tone.matches("bell|clear|soft|rising|pulse|bright")
            && !NotificationTone.isCustom(tone))) tone = "bell";
        Uri sound = cachedSound(tone);
        if (sound == null) {
            tone = "bell";
            sound = cachedSound(tone);
        }
        if (sound == null) {
            tone = "default";
            sound = RingtoneManager.getDefaultUri(RingtoneManager.TYPE_NOTIFICATION);
        }

        // Android keeps channel sounds across app updates. Use a stable URI per tone.
        String channelId = "chat_messages_v1_" + tone;
        if (Build.VERSION.SDK_INT >= 26 && manager.getNotificationChannel(channelId) == null) {
            NotificationChannel channel = new NotificationChannel(channelId, "رسائل الطلبات",
                NotificationManager.IMPORTANCE_HIGH);
            AudioAttributes audio = new AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_NOTIFICATION_COMMUNICATION_INSTANT).build();
            channel.setSound(sound, audio);
            manager.createNotificationChannel(channel);
        }
        if (!binding.equals(preferences(this).getString("binding", ""))) return;

        Intent open = new Intent(this, MainActivity.class).setAction(OPEN_CHAT)
            .setData(Uri.parse(BuildConfig.HOME_URL).buildUpon().appendQueryParameter(CHAT_ORDER, order).build())
            .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        PendingIntent tap = PendingIntent.getActivity(this, 0, open, PendingIntent.FLAG_IMMUTABLE);
        NotificationCompat.Builder notification = new NotificationCompat.Builder(this, channelId)
            .setSmallIcon(android.R.drawable.ic_dialog_email)
            .setContentTitle("driver".equals(BuildConfig.FLAVOR) ? "رسالة من العميل" : "رسالة من الطيار")
            .setContentText("اضغط لفتح محادثة الطلب")
            .setContentIntent(tap)
            .setCategory(NotificationCompat.CATEGORY_MESSAGE)
            .setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setAutoCancel(true)
            .setSound(sound);
        manager.notify("chat:" + id, 0, notification.build());
    }

    private Uri cachedSound(String tone) {
        File directory = new File(getFilesDir(), "chat-tones");
        if (!directory.isDirectory() && !directory.mkdir()) return null;
        File audio = new File(directory, tone + ".wav");
        if (!audio.isFile()) {
            File partial = new File(directory, tone + ".part");
            try (InputStream in = openSound(tone); OutputStream out = new FileOutputStream(partial)) {
                byte[] buffer = new byte[8192];
                int length = 0;
                int n;
                while ((n = in.read(buffer)) != -1) {
                    length += n;
                    if (length > 3_000_000) throw new IOException("Notification sound is too large");
                    out.write(buffer, 0, n);
                }
                if (length <= 44) throw new IOException("Empty notification sound");
            } catch (IOException e) {
                partial.delete();
                return null;
            }
            if (!partial.renameTo(audio)) return null;
        }
        return FileProvider.getUriForFile(this, BuildConfig.APPLICATION_ID + ".fileprovider", audio);
    }

    private InputStream openSound(String tone) throws IOException {
        if (!NotificationTone.isCustom(tone)) {
            return getResources().openRawResource(NotificationTone.resource(tone));
        }
        HttpURLConnection connection = (HttpURLConnection) new URL(
            "https://walla3ha.com/notification-audio/" + tone + ".wav").openConnection();
        connection.setConnectTimeout(2000);
        connection.setReadTimeout(2000);
        connection.setInstanceFollowRedirects(false);
        try {
            if (connection.getResponseCode() != HttpURLConnection.HTTP_OK) throw new IOException("Sound unavailable");
            return new FilterInputStream(connection.getInputStream()) {
                @Override public void close() throws IOException {
                    try { super.close(); } finally { connection.disconnect(); }
                }
            };
        } catch (IOException e) {
            connection.disconnect();
            throw e;
        }
    }
}
