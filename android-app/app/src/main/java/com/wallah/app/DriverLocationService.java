package com.wallah.app;

import android.Manifest;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.location.Location;
import android.location.LocationListener;
import android.location.LocationManager;
import android.media.AudioAttributes;
import android.media.MediaPlayer;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.IBinder;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

public class DriverLocationService extends Service {
    public static final String EXTRA_TOKEN = "driver_token";
    public static final String EXTRA_BASE_URL = "api_base_url";
    private static final String CHANNEL_ID = "wallaha_driver_location";
    private static final String ORDER_CHANNEL_ID = "wallaha_driver_order_offers";
    private static final float ORDER_ALERT_VOLUME = 0.35f;
    private static volatile boolean running;

    static boolean isRunning() { return running; }
    private static final int NOTIFICATION_ID = 7301;
    private static final long UPDATE_INTERVAL_MS = 15000L;
    private static final float UPDATE_DISTANCE_METERS = 0f;

    private LocationManager locationManager;
    private LocationListener locationListener;
    private final ScheduledExecutorService network = Executors.newSingleThreadScheduledExecutor();
    private static final String OFFER_NOTIFICATION_TAG = "wallaha-driver-active-offer";
    private static final int OFFER_NOTIFICATION_ID = 7302;
    private boolean orderPollingScheduled;
    private volatile String token;
    private volatile String baseUrl;
    private long lastSentAt;
    private float lastAccuracy = Float.MAX_VALUE;
    private MediaPlayer offerPlayer;
    private final Handler offerHandler = new Handler(Looper.getMainLooper());
    private long notifiedOrderId, notifiedOfferUntil;
    private int remainingOfferChimes;
    private String offerTone;
    private long offerChimeInterval;
    private final Runnable offerChime = new Runnable() {
        @Override public void run() {
            if (!running || remainingOfferChimes == 0 || notifiedOfferUntil * 1000L <= System.currentTimeMillis()) return;
            if (offerPlayer != null) {
                offerHandler.postDelayed(this, 150);
                return;
            }
            NotificationManager manager = getSystemService(NotificationManager.class);
            if (manager != null && manager.areNotificationsEnabled() &&
                    manager.getCurrentInterruptionFilter() == NotificationManager.INTERRUPTION_FILTER_ALL &&
                    (Build.VERSION.SDK_INT < 26 || manager.getNotificationChannel(ORDER_CHANNEL_ID)
                        .getImportance() >= NotificationManager.IMPORTANCE_DEFAULT)) {
                playOfferTone(offerTone);
            }
            if (remainingOfferChimes > 0) remainingOfferChimes--;
            if (remainingOfferChimes != 0) offerHandler.postDelayed(this, offerChimeInterval);
        }
    };

    @Override public void onCreate() {
        super.onCreate();
        locationManager = (LocationManager) getSystemService(LOCATION_SERVICE);
        createNotificationChannel();
    }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent == null) { stopSelf(); return START_NOT_STICKY; }
        String nextToken = intent.getStringExtra(EXTRA_TOKEN);
        String nextBaseUrl = intent.getStringExtra(EXTRA_BASE_URL);
        if (nextToken != null && !nextToken.trim().isEmpty() && !nextToken.equals(token)) {
            clearOfferNotification();
            token = nextToken;
        }
        if (isValidBase(nextBaseUrl)) baseUrl = nextBaseUrl;
        if (token == null || !isValidBase(baseUrl)) { stopSelf(); return START_NOT_STICKY; }
        startForeground(NOTIFICATION_ID, createNotification());
        running = true;
        beginLocationUpdates();
        if (!orderPollingScheduled) {
            orderPollingScheduled = true;
            network.scheduleWithFixedDelay(this::pollAssignedOrders, 2, 8, TimeUnit.SECONDS);
        }
        return START_NOT_STICKY;
    }

    private boolean isValidBase(String value) {
        if (value == null) return false;
        Uri uri = Uri.parse(value);
        String host = uri.getHost();
        return "https".equals(uri.getScheme()) && ("walla3ha.com".equals(host) || "wellah-production.up.railway.app".equals(host));
    }

    private void createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationManager manager = getSystemService(NotificationManager.class);
            if (manager == null) return;
            NotificationChannel channel = new NotificationChannel(CHANNEL_ID, "موقع الطيار أثناء الشيفت", NotificationManager.IMPORTANCE_LOW);
            channel.setDescription("تحديث موقع الطيار أثناء تشغيل التطبيق في الخلفية");
            manager.createNotificationChannel(channel);

        }
    }

    private void createOrderChannel(NotificationManager manager) {
        if (manager.getNotificationChannel(ORDER_CHANNEL_ID) != null) return;
        NotificationChannel channel = new NotificationChannel(ORDER_CHANNEL_ID, "طلبات الطيار",
            NotificationManager.IMPORTANCE_HIGH);
        channel.setDescription("تنبيه الطيار عند إسناد طلب جديد أثناء الشيفت");
        channel.setSound(null, null); // The service plays the dashboard-selected tone.
        manager.createNotificationChannel(channel);
    }

    private void pollAssignedOrders() {
        String auth = token, base = baseUrl;
        if (auth == null || !isValidBase(base)) return;
        HttpURLConnection connection = null;
        try {
            connection = (HttpURLConnection) new URL(base + "/api/driver/offers").openConnection();
            connection.setRequestMethod("GET");
            connection.setConnectTimeout(7000);
            connection.setReadTimeout(7000);
            connection.setRequestProperty("Authorization", "Bearer " + auth);
            connection.setRequestProperty("Accept", "application/json");
            int status = connection.getResponseCode();
            if (status == HttpURLConnection.HTTP_UNAUTHORIZED) { stopSelf(); return; }
            if (status != HttpURLConnection.HTTP_OK) return;
            try (InputStream stream = connection.getInputStream(); ByteArrayOutputStream bytes = new ByteArrayOutputStream()) {
                byte[] buffer = new byte[4096];
                int count;
                while ((count = stream.read(buffer)) != -1) bytes.write(buffer, 0, count);
                JSONObject payload = new JSONObject(bytes.toString(StandardCharsets.UTF_8.name()));
                String requestedTone = payload.optString("notification_tone");
                String tone = requestedTone.isEmpty() ? "clear" : requestedTone;
                JSONObject repeat = payload.optJSONObject("notification_repeat");
                int chimes = repeat == null ? 0 : repeat.optInt("count", 0);
                int seconds = repeat == null ? 8 : repeat.optInt("interval_seconds", 8);
                JSONArray offers = payload.optJSONArray("offers");
                if (offers == null) return;
                long now = System.currentTimeMillis() / 1000L;
                for (int i = 0; i < offers.length(); i++) {
                    JSONObject offer = offers.optJSONObject(i);
                    if (offer == null) continue;
                    long id = offer.optLong("id", -1), until = offer.optLong("offer_until", 0);
                    if (id > 0 && until > now) {
                        offerHandler.post(() -> {
                            if (auth.equals(token)) showOrderNotification(id, until, tone, chimes, seconds, offer.optString("pickup_label", "").trim());
                        });
                        return;
                    }
                }
                offerHandler.post(() -> { if (auth.equals(token)) clearOfferNotification(); });
            }
        } catch (Exception e) {
            Log.w("DriverLocationService", "Order notification check failed", e);
        } finally {
            if (connection != null) connection.disconnect();
        }
    }

    private synchronized void showOrderNotification(long orderId, long offerUntil, String tone, int chimes, int seconds, String pickupLabel) {
        if (!running || offerUntil * 1000L <= System.currentTimeMillis()) return;
        if (orderId == notifiedOrderId && offerUntil == notifiedOfferUntil) return;
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) return;
        NotificationManager manager = getSystemService(NotificationManager.class);
        if (manager == null || !manager.areNotificationsEnabled()) return;
        Intent launch = getPackageManager().getLaunchIntentForPackage(getPackageName());
        PendingIntent pending = launch == null ? null : PendingIntent.getActivity(this, (int) (orderId & 0x7fffffff), launch,
            PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M ? PendingIntent.FLAG_IMMUTABLE : 0));
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            createOrderChannel(manager);
        }
        Notification.Builder builder = Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
            ? new Notification.Builder(this, ORDER_CHANNEL_ID) : new Notification.Builder(this);
        String message = pickupLabel.isEmpty() ? "وصلك طلب توصيل جديد. افتح التطبيق للاطلاع عليه." : "طلب من " + pickupLabel;
        builder.setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle("ولعه · طلب جديد")
            .setContentText(message)
            .setStyle(new Notification.BigTextStyle().bigText(message))
            .setAutoCancel(true)
            .setOnlyAlertOnce(true)
            .setCategory(Notification.CATEGORY_STATUS)
            .setPriority(Notification.PRIORITY_HIGH);
        if (pending != null) builder.setContentIntent(pending);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            builder.setTimeoutAfter(Math.max(1L, offerUntil * 1000L - System.currentTimeMillis()));
        }
        manager.notify(OFFER_NOTIFICATION_TAG, OFFER_NOTIFICATION_ID, builder.build());
        offerHandler.removeCallbacks(offerChime);
        releaseOfferPlayer(offerPlayer);
        notifiedOrderId = orderId;
        notifiedOfferUntil = offerUntil;
        remainingOfferChimes = chimes == 0 ? -1 : Math.max(1, Math.min(20, chimes));
        offerTone = tone;
        offerChimeInterval = Math.max(1, Math.min(60, seconds)) * 1000L;
        offerChime.run();
    }

    private synchronized void playOfferTone(String tone) {
        if (offerPlayer != null) return;
        AudioAttributes attributes = new AudioAttributes.Builder()
            .setUsage(AudioAttributes.USAGE_NOTIFICATION)
            .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
            .build();
        try {
            offerPlayer = NotificationTone.open(this, tone, attributes);
            if (offerPlayer == null) {
                Log.w("DriverLocationService", "Could not load order alert tone: " + tone);
                return;
            }
            offerPlayer.setOnCompletionListener(this::releaseOfferPlayer);
            offerPlayer.setOnErrorListener((player, what, extra) -> {
                releaseOfferPlayer(player);
                return true;
            });
            NotificationTone.start(offerPlayer, tone, ORDER_ALERT_VOLUME);
        } catch (IOException | RuntimeException e) {
            releaseOfferPlayer(offerPlayer);
            Log.w("DriverLocationService", "Could not play order alert tone", e);
        }
    }

    private synchronized void releaseOfferPlayer(MediaPlayer player) {
        if (player == null || offerPlayer != player) return;
        offerPlayer = null;
        player.release();
    }

    private synchronized void clearOfferNotification() {
        offerHandler.removeCallbacks(offerChime);
        notifiedOrderId = notifiedOfferUntil = 0;
        releaseOfferPlayer(offerPlayer);
        NotificationManager manager = getSystemService(NotificationManager.class);
        if (manager != null) manager.cancel(OFFER_NOTIFICATION_TAG, OFFER_NOTIFICATION_ID);
    }

    private Notification createNotification() {
        Intent launch = getPackageManager().getLaunchIntentForPackage(getPackageName());
        PendingIntent pending = launch == null ? null : PendingIntent.getActivity(this, 0, launch,
            PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M ? PendingIntent.FLAG_IMMUTABLE : 0));
        Notification.Builder builder = Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
            ? new Notification.Builder(this, CHANNEL_ID) : new Notification.Builder(this);
        builder.setSmallIcon(android.R.drawable.ic_menu_mylocation)
            .setContentTitle("ولعه · مشاركة موقع الطيار")
            .setContentText("الموقع يتحدث أثناء الشيفت حتى لو التطبيق في الخلفية")
            .setOngoing(true)
            .setCategory(Notification.CATEGORY_SERVICE);
        if (pending != null) builder.setContentIntent(pending);
        return builder.build();
    }

    private void beginLocationUpdates() {
        if (locationManager == null || locationListener != null) return;
        boolean fine = checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED;
        boolean coarse = checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED;
        if (!fine && !coarse) { stopSelf(); return; }
        locationListener = new LocationListener() {
            @Override public void onLocationChanged(Location location) { sendLocation(location); }
            @Override public void onStatusChanged(String provider, int status, Bundle extras) { }
            @Override public void onProviderDisabled(String provider) { }
            @Override public void onProviderEnabled(String provider) { }
        };
        boolean requested = false;
        try {
            if (locationManager.isProviderEnabled(LocationManager.GPS_PROVIDER)) {
                locationManager.requestLocationUpdates(LocationManager.GPS_PROVIDER, 3000L, UPDATE_DISTANCE_METERS, locationListener);
                requested = true;
            }
        } catch (SecurityException ignored) { }
        try {
            if (locationManager.isProviderEnabled(LocationManager.NETWORK_PROVIDER)) {
                locationManager.requestLocationUpdates(LocationManager.NETWORK_PROVIDER, UPDATE_INTERVAL_MS, UPDATE_DISTANCE_METERS, locationListener);
                requested = true;
            }
        } catch (SecurityException ignored) { }
        if (!requested) { locationListener = null; stopSelf(); }
    }

    private void sendLocation(Location location) {
        final long now = android.os.SystemClock.elapsedRealtime();
        final long measured = location.getElapsedRealtimeNanos() / 1000000L;
        final float accuracy = location.getAccuracy();
        if (!location.hasAccuracy() || !(accuracy > 0 && accuracy <= 150)
                || now - measured > 20000L || measured > now || token == null || !isValidBase(baseUrl)) return;
        if (lastSentAt != 0 && now - lastSentAt < 45000L && accuracy > Math.max(50f, lastAccuracy * 2)) return;
        if (lastSentAt != 0 && now - lastSentAt < UPDATE_INTERVAL_MS && accuracy >= lastAccuracy * 0.7f) return;
        lastAccuracy = accuracy;
        lastSentAt = now;
        final long fixTime = System.currentTimeMillis() - (now - measured);
        final String auth = token, endpoint = baseUrl + "/api/location";
        final double lat = location.getLatitude(), lon = location.getLongitude();
        network.execute(() -> {
            HttpURLConnection connection = null;
            try {
                if (android.os.SystemClock.elapsedRealtime() - measured > 25000L || !auth.equals(token)) return;
                JSONObject body = new JSONObject().put("lat", lat).put("lon", lon)
                    .put("accuracy_m", accuracy).put("fix_ms", fixTime).put("foreground", false);
                connection = (HttpURLConnection) new URL(endpoint).openConnection();
                connection.setRequestMethod("POST");
                connection.setConnectTimeout(12000);
                connection.setReadTimeout(12000);
                connection.setDoOutput(true);
                connection.setRequestProperty("Authorization", "Bearer " + auth);
                connection.setRequestProperty("Content-Type", "application/json; charset=utf-8");
                byte[] data = body.toString().getBytes(StandardCharsets.UTF_8);
                try (OutputStream stream = connection.getOutputStream()) { stream.write(data); }
                int status = connection.getResponseCode();
                if (status == HttpURLConnection.HTTP_UNAUTHORIZED) stopSelf();
            } catch (Exception e) {
                Log.w("DriverLocationService", "Location update failed", e);
            } finally {
                if (connection != null) connection.disconnect();
            }
        });
    }

    @Override public void onDestroy() {
        running = false;
        token = null;
        clearOfferNotification();
        if (locationManager != null && locationListener != null) {
            try { locationManager.removeUpdates(locationListener); } catch (SecurityException ignored) { }
        }
        network.shutdownNow();
        super.onDestroy();
    }

    @Override public IBinder onBind(Intent intent) { return null; }
}
