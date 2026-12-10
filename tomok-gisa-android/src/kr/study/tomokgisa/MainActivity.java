package kr.study.tomokgisa;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.view.WindowManager;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import java.io.ByteArrayInputStream;
import java.io.InputStream;
import java.util.Locale;

/* Top-level helper classes only: the dex tool in this toolchain rejects inner classes compiled by a recent javac. */
public class MainActivity extends Activity implements TextToSpeech.OnInitListener {
    static final String HOST = "app.local";
    WebView web;
    TextToSpeech tts;
    volatile boolean ttsReady = false;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        web = new WebView(this);
        setContentView(web);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setTextZoom(100);
        web.setWebViewClient(new AssetClient(this));
        web.addJavascriptInterface(new TtsBridge(this), "AndroidTTS");
        tts = new TextToSpeech(this, this);
        if (b == null) web.loadUrl("https://" + HOST + "/index.html");
        else web.restoreState(b);
    }

    @Override
    public void onInit(int status) {
        if (status != TextToSpeech.SUCCESS) return;
        try { tts.setLanguage(Locale.KOREAN); } catch (Exception e) { }
        tts.setOnUtteranceProgressListener(new TtsListener(this));
        ttsReady = true;
    }

    void done(String id) {
        runOnUiThread(new JsDone(this, id));
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        web.saveState(out);
    }

    @Override
    public void onBackPressed() {
        if (web.canGoBack()) web.goBack(); else super.onBackPressed();
    }

    @Override
    protected void onDestroy() {
        if (tts != null) { tts.stop(); tts.shutdown(); }
        super.onDestroy();
    }
}

class JsDone implements Runnable {
    final MainActivity a; final String id;
    JsDone(MainActivity a, String id) { this.a = a; this.id = id; }
    @Override public void run() {
        if (a.web != null) a.web.evaluateJavascript("window.__ttsDone&&window.__ttsDone(" + id + ")", null);
    }
}

class TtsListener extends UtteranceProgressListener {
    final MainActivity a;
    TtsListener(MainActivity a) { this.a = a; }
    @Override public void onStart(String id) { }
    @Override public void onDone(String id) { a.done(id); }
    @Override public void onError(String id) { a.done(id); }
}

class TtsBridge {
    final MainActivity a;
    TtsBridge(MainActivity a) { this.a = a; }
    @JavascriptInterface
    public void speak(String text, float rate, int id) {
        String sid = String.valueOf(id);
        if (!a.ttsReady) { a.web.postDelayed(new JsDone(a, sid), 600); return; }
        a.tts.setSpeechRate(rate <= 0 ? 1f : rate);
        a.tts.speak(text, TextToSpeech.QUEUE_FLUSH, null, sid);
    }
    @JavascriptInterface
    public void stop() {
        if (a.ttsReady) a.tts.stop();
    }
}

class AssetClient extends WebViewClient {
    final MainActivity a;
    AssetClient(MainActivity a) { this.a = a; }
    @Override
    public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r) {
        Uri u = r.getUrl();
        if (!MainActivity.HOST.equals(u.getHost())) {
            return new WebResourceResponse("text/plain", "utf-8", new ByteArrayInputStream(new byte[0]));
        }
        String p = u.getPath();
        if (p == null || p.equals("/")) p = "/index.html";
        try {
            InputStream in = a.getAssets().open(p.substring(1));
            String mime = p.endsWith(".json") ? "application/json" : p.endsWith(".html") ? "text/html" : "application/octet-stream";
            return new WebResourceResponse(mime, "utf-8", in);
        } catch (Exception e) {
            return new WebResourceResponse("text/plain", "utf-8", 404, "Not Found", null, new ByteArrayInputStream(new byte[0]));
        }
    }
    @Override
    public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
        Uri u = r.getUrl();
        if (MainActivity.HOST.equals(u.getHost())) return false;
        try { a.startActivity(new Intent(Intent.ACTION_VIEW, u)); } catch (Exception e) { }
        return true;
    }
}
