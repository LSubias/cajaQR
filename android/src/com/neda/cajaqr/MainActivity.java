package com.neda.cajaqr;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Toast;

public final class MainActivity extends Activity {
    private static final String HOST = "caja-qr-zeta.vercel.app";
    private static final String HOME = "https://" + HOST + "/";
    private static final int PICK_FILE = 1;

    private WebView browser;
    private ValueCallback<Uri[]> fileSelection;

    @Override
    public void onCreate(Bundle state) {
        super.onCreate(state);
        browser = new WebView(this);
        browser.getSettings().setJavaScriptEnabled(true);
        browser.getSettings().setDomStorageEnabled(true);
        browser.getSettings().setAllowFileAccess(false);
        browser.getSettings().setAllowContentAccess(false);
        browser.setWebViewClient(new CajaNavigation());
        browser.setWebChromeClient(new CajaUploads());
        setContentView(browser);
        if (state == null || browser.restoreState(state) == null) {
            browser.loadUrl(HOME);
        }
    }

    private final class CajaNavigation extends WebViewClient {
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            Uri uri = request.getUrl();
            String scheme = uri.getScheme();
            boolean https = "https".equalsIgnoreCase(scheme);
            if (https && HOST.equalsIgnoreCase(uri.getHost())
                    && (uri.getPort() == -1 || uri.getPort() == 443)
                    && !"/administracion".equals(uri.getPath())) {
                return false;
            }
            if (request.isForMainFrame() && (https || "mercadopago".equals(scheme))) {
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, uri)
                            .addCategory(Intent.CATEGORY_BROWSABLE));
                } catch (ActivityNotFoundException exception) {
                    Toast.makeText(MainActivity.this, "No se pudo abrir el enlace.",
                            Toast.LENGTH_SHORT).show();
                }
            }
            return true;
        }
    }

    private final class CajaUploads extends WebChromeClient {
        @Override
        public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback,
                FileChooserParams parameters) {
            if (fileSelection != null) {
                fileSelection.onReceiveValue(null);
            }
            fileSelection = callback;
            try {
                startActivityForResult(parameters.createIntent(), PICK_FILE);
            } catch (ActivityNotFoundException exception) {
                fileSelection = null;
                callback.onReceiveValue(null);
            }
            return true;
        }
    }

    @Override
    protected void onSaveInstanceState(Bundle state) {
        browser.saveState(state);
        super.onSaveInstanceState(state);
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request == PICK_FILE && fileSelection != null) {
            fileSelection.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result, data));
            fileSelection = null;
        }
    }

    @Override
    public void onBackPressed() {
        if (browser.canGoBack()) {
            browser.goBack();
        } else {
            super.onBackPressed();
        }
    }
}
