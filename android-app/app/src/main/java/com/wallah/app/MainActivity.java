package com.wallah.app;

import android.Manifest;
import android.app.Activity;
import android.app.NotificationManager;
import android.content.ClipData;
import android.content.Intent;
import android.content.IntentSender;
import android.content.pm.PackageManager;
import android.location.Location;
import android.location.LocationListener;
import android.location.LocationManager;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.provider.MediaStore;
import android.webkit.GeolocationPermissions;
import android.webkit.PermissionRequest;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.webkit.JavascriptInterface;
import android.widget.Toast;
import android.os.Build;
import android.os.SystemClock;
import com.google.android.gms.common.api.ResolvableApiException;
import com.google.firebase.FirebaseApp;
import com.google.firebase.messaging.FirebaseMessaging;
import com.google.android.gms.location.LocationRequest;
import com.google.android.gms.location.LocationServices;
import com.google.android.gms.location.LocationSettingsRequest;
import com.google.android.gms.location.Priority;
import androidx.core.content.FileProvider;
import androidx.webkit.JavaScriptReplyProxy;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.File;
import java.io.IOException;
import java.net.URLDecoder;
import java.util.Collections;
import java.util.UUID;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

public class MainActivity extends Activity {
    private static final String HOST = "wellah-production.up.railway.app";
    private static boolean isAppHost(String host) {
        return HOST.equals(host) || "walla3ha.com".equals(host);
    }
    private static final int LOCATION_REQUEST = 41;
    private static final int FILE_REQUEST = 42;
    private static final int CAMERA_REQUEST = 43;
    private static final int LOCATION_SETTINGS_REQUEST = 44;
    private static final int NOTIFICATION_REQUEST = 45;
    private static final int CUSTOMER_LOCATION_REQUEST = 46;
    private static final int STORE_PHOTO_REQUEST = 47;
    private static final int CHAT_NOTIFICATION_REQUEST = 48;
    private JavaScriptReplyProxy pendingChatPermission;
    private String pendingChatSession;
    private final Handler gpsHandler = new Handler(Looper.getMainLooper());
    private JavaScriptReplyProxy customerGpsReply;
    private LocationListener customerGpsListener;
    private final Runnable customerGpsTimeout = () -> finishCustomerGps(null, "timeout");
    private static final long BACK_PRESS_WINDOW_MS = 2000;
    private PermissionRequest cameraRequest;
    private WebView web;
    private boolean driverPageLoaded = false;
    private Bundle pendingState;
    private String pendingDestination;
    private boolean appUpdated;
    private boolean gpsPromptShown;
    private boolean notificationPermissionAsked;
    private ValueCallback<Uri[]> fileCallback;
    private File storePhotoFile;
    private Uri storePhotoUri;
    private GeolocationPermissions.Callback locationCallback;
    private String locationOrigin;
    private long lastBackPressAt;
    private Intent pendingDriverServiceIntent;
    private static final Pattern COORDS = Pattern.compile("^\\s*(-?\\d+(?:\\.\\d+)?)\\s*,\\s*(-?\\d+(?:\\.\\d+)?)(?:\\s*\\(([^)]*)\\))?\\s*$");

    private String incomingLocation(Intent intent) {
        if (!"customer".equals(BuildConfig.FLAVOR) || intent == null || !Intent.ACTION_VIEW.equals(intent.getAction())) return null;
        Uri uri = intent.getData();
        if (uri == null || !"geo".equalsIgnoreCase(uri.getScheme())) return null;
        String location = uri.getSchemeSpecificPart();
        if (location == null) return null;
        String[] sections = location.split("\\?", 2);
        String coordinates = sections[0];
        if (sections.length > 1) for (String param : sections[1].split("&")) {
            if (param.startsWith("q=")) {
                try { coordinates = URLDecoder.decode(param.substring(2), "UTF-8"); } catch (Exception ignored) { return null; }
                break;
            }
        }
        Matcher match = COORDS.matcher(coordinates);
        if (!match.matches()) return null;
        try {
            double lat = Double.parseDouble(match.group(1)), lon = Double.parseDouble(match.group(2));
            if (!Double.isFinite(lat) || !Double.isFinite(lon) || Math.abs(lat) > 90 || Math.abs(lon) > 180) return null;
            Uri.Builder destination = Uri.parse(BuildConfig.HOME_URL).buildUpon()
                .appendQueryParameter("ride_dest_lat", String.valueOf(lat))
                .appendQueryParameter("ride_dest_lon", String.valueOf(lon));
            if (match.group(3) != null && !match.group(3).trim().isEmpty()) destination.appendQueryParameter("ride_dest_name", match.group(3).trim());
            return destination.build().toString();
        } catch (NumberFormatException ignored) { return null; }
    }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().setStatusBarColor(0xffe95716);
        getWindow().setNavigationBarColor(0xffe95716);
        web = new WebView(this);
        if ("driver".equals(BuildConfig.FLAVOR)) web.setKeepScreenOn(true);
        web.setFitsSystemWindows(true);
        setContentView(web);
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setGeolocationEnabled(true);
        settings.setMediaPlaybackRequiresUserGesture(false);
        settings.setAllowFileAccess(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        android.content.SharedPreferences appPrefs = getSharedPreferences("app_updates", MODE_PRIVATE);
        appUpdated = appPrefs.getInt("version", 0) != BuildConfig.VERSION_CODE;
        if (appUpdated) {
            web.clearCache(true);
            appPrefs.edit().putInt("version", BuildConfig.VERSION_CODE).apply();
        }
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri url = request.getUrl();
                if ("https".equals(url.getScheme()) && isAppHost(url.getHost())) return false;
                if (request.isForMainFrame()) {
                    try { startActivity(new Intent(Intent.ACTION_VIEW, url)); } catch (Exception ignored) { }
                }
                return true;
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override public void onGeolocationPermissionsShowPrompt(String origin, GeolocationPermissions.Callback callback) {
                Uri uri = Uri.parse(origin);
                if (!"https".equals(uri.getScheme()) || !isAppHost(uri.getHost())) { callback.invoke(origin, false, false); return; }
                if (checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED || checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED) {
                    callback.invoke(origin, true, false);
                } else {
                    locationCallback = callback;
                    locationOrigin = origin;
                    requestPermissions(new String[]{Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION}, LOCATION_REQUEST);
                }
            }
            @Override public void onPermissionRequest(PermissionRequest request) {
                runOnUiThread(() -> {
                    Uri origin = request.getOrigin();
                    boolean cameraOnly = request.getResources().length == 1 && PermissionRequest.RESOURCE_VIDEO_CAPTURE.equals(request.getResources()[0]);
                    if (!"https".equals(origin.getScheme()) || !isAppHost(origin.getHost()) || !cameraOnly || !"driver".equals(BuildConfig.FLAVOR)) { request.deny(); return; }
                    if (cameraRequest != null) { request.deny(); return; }
                    if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) request.grant(new String[]{PermissionRequest.RESOURCE_VIDEO_CAPTURE});
                    else { cameraRequest = request; requestPermissions(new String[]{Manifest.permission.CAMERA}, CAMERA_REQUEST); }
                });
            }
            @Override public void onPermissionRequestCanceled(PermissionRequest request) { if (cameraRequest == request) cameraRequest = null; }
            @Override public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
                if (fileCallback != null) fileCallback.onReceiveValue(null);
                fileCallback = callback;
                if (isStoreProductCamera(view.getUrl(), params.getAcceptTypes())) {
                    openStoreProductCamera();
                    return true;
                }
                try {
                    if ("driver".equals(BuildConfig.FLAVOR) && params.isCaptureEnabled()) {
                        startActivityForResult(new Intent(MainActivity.this, CameraCaptureActivity.class), FILE_REQUEST);
                    } else {
                        startActivityForResult(params.createIntent(), FILE_REQUEST);
                    }
                    return true;
                } catch (Exception e) {
                    fileCallback = null;
                    callback.onReceiveValue(null);
                    return false;
                }
            }
        });
        web.addJavascriptInterface(new DriverBridge(), "WallahaNative");
        if (("customer".equals(BuildConfig.FLAVOR) || "driver".equals(BuildConfig.FLAVOR))
                && WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) {
            WebViewCompat.addWebMessageListener(web, "driver".equals(BuildConfig.FLAVOR) ? "WallahaDriverGps" : "WallahaCustomerGps",
                Collections.singleton("https://walla3ha.com"),
                (view, message, origin, isMainFrame, reply) -> {
                    if (!isMainFrame || !"locate".equals(message.getData())) return;
                    if (customerGpsReply != null) return;
                    customerGpsReply = reply;
                    if (checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) != PackageManager.PERMISSION_GRANTED) {
                        requestPermissions(new String[]{Manifest.permission.ACCESS_FINE_LOCATION,
                            Manifest.permission.ACCESS_COARSE_LOCATION}, CUSTOMER_LOCATION_REQUEST);
                    } else {
                        startCustomerGps();
                    }
                });
        }
        if ("store".equals(BuildConfig.FLAVOR)
                && WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) {
            WebViewCompat.addWebMessageListener(web, "WallahaStoreAlerts", Collections.singleton("https://walla3ha.com"),
                (view, message, origin, isMainFrame, reply) -> {
                    String url = view.getUrl();
                    if (!isMainFrame || url == null || !"/store".equals(Uri.parse(url).getPath())) return;
                    reply.postMessage(configureStoreAlerts(message.getData()));
                });
        }
        if (ChatMessagingService.supportedRole() && WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) {
            WebViewCompat.addWebMessageListener(web, "WallahaChatAlerts", Collections.singleton("https://walla3ha.com"),
                (view, message, origin, isMainFrame, reply) -> {
                    if (!isMainFrame) return;
                    configureChatAlerts(message.getData(), reply);
                });
        }
        pendingDestination = incomingChat(getIntent());
        if (pendingDestination == null) pendingDestination = incomingLocation(getIntent());
        pendingState = state;
        loadInitialPage();
    }

    private void configureChatAlerts(String message, JavaScriptReplyProxy reply) {
        if ("stop".equals(message)) {
            pendingChatPermission = null;
            pendingChatSession = null;
            android.content.SharedPreferences prefs = ChatMessagingService.preferences(this);
            prefs.edit().clear().apply();
            NotificationManager manager = getSystemService(NotificationManager.class);
            if (manager != null) {
                for (android.service.notification.StatusBarNotification notification : manager.getActiveNotifications()) {
                    String tag = notification.getTag();
                    if (tag != null && tag.startsWith("chat:")) manager.cancel(tag, notification.getId());
                }
            }
            return;
        }
        if (!ChatMessagingService.supportedRole()) return;
        try {
            JSONObject request = new JSONObject(message);
            String session = request.getString("session");
            if (!session.matches("[a-f0-9]{64}")) return;
            boolean prompt = request.optBoolean("prompt");
            android.content.SharedPreferences prefs = ChatMessagingService.preferences(this);
            if (!session.equals(prefs.getString("session", ""))) {
                prefs.edit().clear().apply();
                if (!prompt) {
                    reply.postMessage("inactive");
                    return;
                }
            }
            if (FirebaseApp.getApps(this).isEmpty()) {
                reply.postMessage("unavailable");
                return;
            }
            if (Build.VERSION.SDK_INT >= 33 &&
                checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
                if (!prompt || pendingChatPermission != null) {
                    reply.postMessage("permission");
                    return;
                }
                pendingChatPermission = reply;
                pendingChatSession = session;
                requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, CHAT_NOTIFICATION_REQUEST);
                return;
            }
            chatRegistration(session, reply);
        } catch (JSONException ignored) {
            reply.postMessage("unavailable");
        }
    }

    private void chatRegistration(String session, JavaScriptReplyProxy reply) {
        NotificationManager manager = getSystemService(NotificationManager.class);
        if (manager == null || !manager.areNotificationsEnabled()) {
            reply.postMessage("permission");
            return;
        }
        android.content.SharedPreferences prefs = ChatMessagingService.preferences(this);
        String binding = prefs.getString("binding", UUID.randomUUID().toString());
        prefs.edit().putString("session", session).putString("binding", binding).apply();
        FirebaseMessaging.getInstance().getToken().addOnCompleteListener(task -> {
            if (!binding.equals(prefs.getString("binding", ""))) return;
            if (!task.isSuccessful()) {
                reply.postMessage("unavailable");
                return;
            }
            try {
                reply.postMessage(new JSONObject().put("registration", task.getResult())
                    .put("binding", binding).toString());
            } catch (JSONException ignored) {
                reply.postMessage("unavailable");
            }
        });
    }

    private String incomingChat(Intent intent) {
        if (!ChatMessagingService.supportedRole() || intent == null
            || !ChatMessagingService.OPEN_CHAT.equals(intent.getAction()) || intent.getData() == null) return null;
        Uri data = intent.getData();
        if (!"https".equals(data.getScheme()) || !"walla3ha.com".equals(data.getHost())) return null;
        String order = data.getQueryParameter(ChatMessagingService.CHAT_ORDER);
        if (order == null || !order.matches("[1-9][0-9]{0,17}")) return null;
        return Uri.parse(BuildConfig.HOME_URL).buildUpon()
            .appendQueryParameter(ChatMessagingService.CHAT_ORDER, order).build().toString();
    }

    private String configureStoreAlerts(String message) {
        Intent service = new Intent(this, StoreOrderAlertService.class);
        if ("stop".equals(message)) {
            stopService(service);
            return "stopped";
        }
        if (message == null || !hasWindowFocus()) return "inactive";
        try {
            JSONObject action = new JSONObject(message);
            String token = action.optString("token");
            if (!token.matches("[A-Za-z0-9_-]{43}")) return "inactive";
            if (Build.VERSION.SDK_INT >= 33 &&
                checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
                if (action.optBoolean("prompt")) {
                    requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, NOTIFICATION_REQUEST);
                }
                return "permission";
            }
            NotificationManager manager = getSystemService(NotificationManager.class);
            if (manager == null || !manager.areNotificationsEnabled()) return "permission";
            JSONArray ids = action.getJSONArray("baseline");
            long[] baseline = new long[ids.length()];
            for (int i = 0; i < ids.length(); i++) baseline[i] = ids.getLong(i);
            service.putExtra("token", token).putExtra("baseline", baseline);
            if (Build.VERSION.SDK_INT >= 26) startForegroundService(service);
            else startService(service);
            return "started";
        } catch (JSONException | IllegalStateException | SecurityException ignored) {
            return "inactive";
        }
    }

    private void loadInitialPage() {
        if (driverPageLoaded) return;
        driverPageLoaded = true;
        if (pendingDestination != null) web.loadUrl(pendingDestination);
        else if (pendingState != null && !appUpdated) web.restoreState(pendingState);
        else web.loadUrl(Uri.parse(BuildConfig.HOME_URL).buildUpon()
            .appendQueryParameter("app_version", BuildConfig.VERSION_NAME).build().toString());
        pendingState = null;
    }

    @Override protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        String destination = incomingChat(intent);
        if (destination == null) destination = incomingLocation(intent);
        if (destination != null && web != null) web.loadUrl(destination);
    }

    @Override protected void onPause() {
        ChatMessagingService.foreground = false;
        super.onPause();
    }

    @Override protected void onResume() {
        super.onResume();
        ChatMessagingService.foreground = ChatMessagingService.supportedRole();
        if (!"customer".equals(BuildConfig.FLAVOR) && !"driver".equals(BuildConfig.FLAVOR)) return;
        LocationManager locationManager = (LocationManager) getSystemService(LOCATION_SERVICE);
        boolean locationEnabled;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            locationEnabled = locationManager != null && locationManager.isLocationEnabled();
        } else {
            locationEnabled = locationManager != null && (locationManager.isProviderEnabled(LocationManager.GPS_PROVIDER)
                || locationManager.isProviderEnabled(LocationManager.NETWORK_PROVIDER));
        }
        if (locationEnabled) {
            gpsPromptShown = false;
            return;
        }
        if (gpsPromptShown || isFinishing() || isDestroyed()) return;
        gpsPromptShown = true;
        requestGpsEnablement();
    }

    private void startCustomerGps() {
        if (customerGpsReply == null) return;
        if (checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) != PackageManager.PERMISSION_GRANTED) {
            finishCustomerGps(null, "permission");
            return;
        }
        LocationManager manager = getSystemService(LocationManager.class);
        if (manager == null || !manager.isProviderEnabled(LocationManager.GPS_PROVIDER)) {
            finishCustomerGps(null, "disabled");
            return;
        }

        long started = SystemClock.elapsedRealtimeNanos();
        customerGpsListener = new LocationListener() {
            @Override public void onLocationChanged(Location fix) {
                if (customerGpsListener != this || fix.getElapsedRealtimeNanos() < started
                        || !fix.hasAccuracy() || !(fix.getAccuracy() > 0 && fix.getAccuracy() <= ("driver".equals(BuildConfig.FLAVOR) ? 75 : 15))) return;
                finishCustomerGps(fix, null);
            }

            @Override public void onProviderDisabled(String provider) {
                if (customerGpsListener == this) finishCustomerGps(null, "disabled");
            }

            @Override public void onProviderEnabled(String provider) {}
            @Override public void onStatusChanged(String provider, int status, Bundle extras) {}
        };
        try {
            manager.requestLocationUpdates(LocationManager.GPS_PROVIDER, 1000L, 0f,
                customerGpsListener, Looper.getMainLooper());
            gpsHandler.postDelayed(customerGpsTimeout, 25000L);
        } catch (SecurityException | IllegalArgumentException error) {
            finishCustomerGps(null, "unavailable");
        }
    }

    private void finishCustomerGps(Location fix, String error) {
        gpsHandler.removeCallbacks(customerGpsTimeout);
        if (customerGpsListener != null) {
            LocationManager manager = getSystemService(LocationManager.class);
            if (manager != null) manager.removeUpdates(customerGpsListener);
            customerGpsListener = null;
        }
        JavaScriptReplyProxy reply = customerGpsReply;
        customerGpsReply = null;
        if (reply == null) return;
        if (fix == null) {
            reply.postMessage("{\"error\":\"" + error + "\"}");
        } else {
            reply.postMessage("{\"latitude\":" + fix.getLatitude() + ",\"longitude\":"
                + fix.getLongitude() + ",\"accuracy\":" + fix.getAccuracy() + "}");
        }
    }

    @Override protected void onStop() {
        if (customerGpsListener != null) finishCustomerGps(null, "unavailable");
        super.onStop();
    }

    private void requestGpsEnablement() {
        try {
            LocationRequest locationRequest = new LocationRequest.Builder(Priority.PRIORITY_HIGH_ACCURACY, 10000L).build();
            LocationSettingsRequest settingsRequest = new LocationSettingsRequest.Builder()
                .addLocationRequest(locationRequest)
                .setAlwaysShow(true)
                .build();
            LocationServices.getSettingsClient(this).checkLocationSettings(settingsRequest)
                .addOnSuccessListener(this, response -> gpsPromptShown = false)
                .addOnFailureListener(this, error -> {
                    if (error instanceof ResolvableApiException) {
                        try {
                            ((ResolvableApiException) error).startResolutionForResult(this, LOCATION_SETTINGS_REQUEST);
                        } catch (IntentSender.SendIntentException ignored) {
                            openLocationSettings();
                        }
                    } else {
                        openLocationSettings();
                    }
                });
        } catch (Exception ignored) {
            openLocationSettings();
        }
    }

    private void openLocationSettings() {
        try { startActivity(new Intent(Settings.ACTION_LOCATION_SOURCE_SETTINGS)); }
        catch (Exception ignored) { startActivity(new Intent(Settings.ACTION_SETTINGS)); }
    }

    @Override public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grants) {
        super.onRequestPermissionsResult(requestCode, permissions, grants);
        if (requestCode == CHAT_NOTIFICATION_REQUEST && pendingChatPermission != null) {
            JavaScriptReplyProxy reply = pendingChatPermission;
            String session = pendingChatSession;
            pendingChatPermission = null;
            pendingChatSession = null;
            if (grants.length > 0 && grants[0] == PackageManager.PERMISSION_GRANTED) chatRegistration(session, reply);
            else reply.postMessage("permission");
        }
        if (requestCode == CUSTOMER_LOCATION_REQUEST) startCustomerGps();
        if (requestCode == NOTIFICATION_REQUEST) {
            notificationPermissionAsked = true;
            startPendingDriverService();
        }
        if (requestCode == CAMERA_REQUEST && cameraRequest != null) {
            PermissionRequest pending = cameraRequest; cameraRequest = null;
            if (grants.length > 0 && grants[0] == PackageManager.PERMISSION_GRANTED) pending.grant(new String[]{PermissionRequest.RESOURCE_VIDEO_CAPTURE});
            else pending.deny();
        }
        if (requestCode == LOCATION_REQUEST && locationCallback != null) {
            boolean allowed = false;
            for (int result : grants) if (result == PackageManager.PERMISSION_GRANTED) allowed = true;
            locationCallback.invoke(locationOrigin, allowed, false);
            locationCallback = null;
            locationOrigin = null;
            if (allowed) startPendingDriverService();
            else {
                pendingDriverServiceIntent = null;
                if (web != null) web.evaluateJavascript("clearBackgroundTrackingToken()", null);
            }
        }
    }

    @Override protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == LOCATION_SETTINGS_REQUEST && resultCode == RESULT_OK) gpsPromptShown = false;
        if (requestCode == STORE_PHOTO_REQUEST) {
            finishStorePhoto(resultCode == RESULT_OK);
            return;
        }
        if (requestCode == FILE_REQUEST && fileCallback != null) {
            Uri[] results = null;
            if (resultCode == RESULT_OK && data != null && data.getData() != null) {
                results = new Uri[]{data.getData()};
            } else if (resultCode == RESULT_OK) {
                results = WebChromeClient.FileChooserParams.parseResult(resultCode, data);
            }
            fileCallback.onReceiveValue(results);
            fileCallback = null;
        }
    }

    private boolean isStoreProductCamera(String pageUrl, String[] acceptTypes) {
        if (!"store".equals(BuildConfig.FLAVOR) || pageUrl == null
            || acceptTypes.length != 1 || !"image/jpeg".equalsIgnoreCase(acceptTypes[0])) return false;
        Uri page = Uri.parse(pageUrl);
        return "https".equals(page.getScheme()) && isAppHost(page.getHost()) && "/store".equals(page.getPath());
    }

    private void openStoreProductCamera() {
        try {
            File directory = new File(getCacheDir(), "order-captures");
            if (!directory.isDirectory() && !directory.mkdirs()) throw new IOException("Camera cache unavailable");
            storePhotoFile = File.createTempFile("wallah-product-", ".jpg", directory);
            storePhotoUri = FileProvider.getUriForFile(this, getPackageName() + ".fileprovider", storePhotoFile);
            Intent camera = new Intent(MediaStore.ACTION_IMAGE_CAPTURE)
                .putExtra(MediaStore.EXTRA_OUTPUT, storePhotoUri)
                .addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
            camera.setClipData(ClipData.newRawUri("Product photo", storePhotoUri));
            startActivityForResult(camera, STORE_PHOTO_REQUEST);
        } catch (IOException | RuntimeException error) {
            finishStorePhoto(false);
            Toast.makeText(this, "تعذر فتح تطبيق الكاميرا على الموبايل", Toast.LENGTH_LONG).show();
        }
    }

    private void finishStorePhoto(boolean captured) {
        Uri[] result = null;
        if (storePhotoUri != null) {
            revokeUriPermission(storePhotoUri,
                Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
        }
        if (captured && storePhotoFile != null && storePhotoFile.length() > 0) {
            result = new Uri[]{storePhotoUri};
        } else if (storePhotoFile != null) {
            storePhotoFile.delete();
            if (captured) Toast.makeText(this, "تعذر حفظ صورة المنتج", Toast.LENGTH_LONG).show();
        }
        storePhotoFile = null;
        storePhotoUri = null;
        ValueCallback<Uri[]> callback = fileCallback;
        fileCallback = null;
        if (callback != null) callback.onReceiveValue(result);
    }

    @Override protected void onSaveInstanceState(Bundle out) {
        web.saveState(out);
        super.onSaveInstanceState(out);
    }

    @Override public void onBackPressed() {
        handleBackPressed();
    }

    private void handleBackPressed() {
        if (web.canGoBack()) {
            web.goBack();
            lastBackPressAt = 0;
            return;
        }
        long now = SystemClock.elapsedRealtime();
        if (lastBackPressAt != 0 && now - lastBackPressAt <= BACK_PRESS_WINDOW_MS) {
            finish();
            return;
        }
        lastBackPressAt = now;
        Toast.makeText(this, "اضغط مرة ثانية للخروج", Toast.LENGTH_SHORT).show();
    }

    private final class DriverBridge {
        @JavascriptInterface public boolean opensStoreProductCamera() {
            return "store".equals(BuildConfig.FLAVOR);
        }

        @JavascriptInterface public void startDriverTracking(String token, String baseUrl) {
            if (!"driver".equals(BuildConfig.FLAVOR) || token == null || token.trim().isEmpty()) return;
            Uri base = Uri.parse(baseUrl == null ? "" : baseUrl);
            if (!"https".equals(base.getScheme()) || !isAppHost(base.getHost())) return;
            pendingDriverServiceIntent = new Intent(MainActivity.this, DriverLocationService.class)
                .putExtra(DriverLocationService.EXTRA_TOKEN, token)
                .putExtra(DriverLocationService.EXTRA_BASE_URL, base.buildUpon().path("").clearQuery().fragment(null).build().toString());
            startPendingDriverService();
        }

        @JavascriptInterface public boolean handlesRepeatingOrderAlerts() {
            NotificationManager manager = getSystemService(NotificationManager.class);
            return "driver".equals(BuildConfig.FLAVOR) && DriverLocationService.isRunning()
                && manager != null && manager.areNotificationsEnabled();
        }

        @JavascriptInterface public void stopDriverTracking() {
            if ("driver".equals(BuildConfig.FLAVOR)) {
                pendingDriverServiceIntent = null;
                stopService(new Intent(MainActivity.this, DriverLocationService.class));
            }
        }
    }

    private void startPendingDriverService() {
        if (pendingDriverServiceIntent == null) return;
        if (Build.VERSION.SDK_INT >= 33 &&
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED &&
            !notificationPermissionAsked) {
            notificationPermissionAsked = true;
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, NOTIFICATION_REQUEST);
            return;
        }
        if (checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) != PackageManager.PERMISSION_GRANTED &&
            checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) != PackageManager.PERMISSION_GRANTED) return;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) startForegroundService(pendingDriverServiceIntent);
        else startService(pendingDriverServiceIntent);
    }

    @Override protected void onDestroy() {
        finishCustomerGps(null, "unavailable");
        if (fileCallback != null) fileCallback.onReceiveValue(null);
        if (cameraRequest != null) { cameraRequest.deny(); cameraRequest = null; }
        web.destroy();
        super.onDestroy();
    }
}
