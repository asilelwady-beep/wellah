package com.wallah.app;

import android.content.Context;
import android.media.AudioAttributes;
import android.media.MediaPlayer;

import java.io.IOException;
import java.util.regex.Pattern;

final class NotificationTone {
    private static final Pattern CUSTOM_ID = Pattern.compile("custom-[0-9a-f]{64}");

    private NotificationTone() {}

    static boolean isCustom(String tone) {
        return tone != null && CUSTOM_ID.matcher(tone).matches();
    }

    static MediaPlayer open(Context context, String tone, AudioAttributes attributes) throws IOException {
        if (!isCustom(tone)) return MediaPlayer.create(context, resource(tone), attributes, 0);
        MediaPlayer player = new MediaPlayer();
        try {
            player.setAudioAttributes(attributes);
            player.setDataSource("https://walla3ha.com/notification-audio/" + tone + ".wav");
            return player;
        } catch (IOException | RuntimeException error) {
            player.release();
            throw error;
        }
    }

    static void start(MediaPlayer player, String tone, float volume) {
        if (isCustom(tone)) {
            player.setOnPreparedListener(ready -> play(ready, volume));
            player.prepareAsync();
        } else {
            play(player, volume);
        }
    }

    private static void play(MediaPlayer player, float volume) {
        player.setVolume(volume, volume);
        player.start();
    }

    private static int resource(String tone) {
        switch (tone) {
            case "soft": return R.raw.tone_soft;
            case "bell": return R.raw.tone_bell;
            case "rising": return R.raw.tone_rising;
            case "pulse": return R.raw.tone_pulse;
            case "bright": return R.raw.tone_bright;
            default: return R.raw.tone_clear;
        }
    }
}
