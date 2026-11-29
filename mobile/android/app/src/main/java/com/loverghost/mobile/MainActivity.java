package com.loverghost.mobile;

import android.app.Activity;
import android.app.AlertDialog;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.webkit.CookieManager;
import android.webkit.SafeBrowsingResponse;
import android.webkit.SslErrorHandler;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;
import android.net.http.SslError;

import java.net.URI;

public final class MainActivity extends Activity {
    private static final String PREFS = "loverghost_mobile";
    private static final String SERVER_URL = "server_url";
    private static final int INK = Color.rgb(28, 42, 40);
    private static final int MUTED = Color.rgb(105, 123, 119);
    private static final int GREEN = Color.rgb(45, 106, 97);
    private FrameLayout content;
    private WebView webView;
    private ProgressBar progress;
    private TextView status;
    private URI baseUri;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().setStatusBarColor(Color.rgb(16, 35, 33));
        getWindow().setNavigationBarColor(Color.rgb(16, 35, 33));
        getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
        baseUri = readSavedUri();
        showShell();
        if (baseUri == null) showConnectionForm(); else connect(baseUri);
    }

    private URI readSavedUri() {
        String saved = getSharedPreferences(PREFS, MODE_PRIVATE).getString(SERVER_URL, "");
        if (saved.isEmpty()) return null;
        try { return ServerAddress.parse(saved); }
        catch (IllegalArgumentException ignored) { return null; }
    }

    private void showShell() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.rgb(246, 248, 245));

        LinearLayout toolbar = new LinearLayout(this);
        toolbar.setGravity(Gravity.CENTER_VERTICAL);
        toolbar.setPadding(dp(18), dp(8), dp(12), dp(8));
        toolbar.setBackgroundColor(Color.rgb(16, 35, 33));
        TextView title = new TextView(this);
        title.setText("LoverGhost");
        title.setTextColor(Color.WHITE);
        title.setTextSize(20);
        title.setTypeface(null, 1);
        toolbar.addView(title, new LinearLayout.LayoutParams(0, dp(48), 1));
        Button settings = new Button(this);
        settings.setText("连接设置");
        settings.setTextColor(Color.WHITE);
        settings.setBackgroundTintList(android.content.res.ColorStateList.valueOf(GREEN));
        settings.setOnClickListener(view -> showConnectionForm());
        toolbar.addView(settings, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, dp(44)));
        root.addView(toolbar);

        status = new TextView(this);
        status.setTextColor(MUTED);
        status.setTextSize(12);
        status.setPadding(dp(16), dp(5), dp(16), dp(5));
        status.setBackgroundColor(Color.rgb(235, 241, 237));
        root.addView(status);

        content = new FrameLayout(this);
        root.addView(content, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1));
        setContentView(root);
    }

    private void showConnectionForm() {
        if (content == null) return;
        content.removeAllViews();
        LinearLayout form = new LinearLayout(this);
        form.setOrientation(LinearLayout.VERTICAL);
        form.setPadding(dp(22), dp(24), dp(22), dp(18));
        form.setBackgroundColor(Color.rgb(246, 248, 245));

        TextView heading = new TextView(this);
        heading.setText("连接本机 LoverGhost");
        heading.setTextColor(INK);
        heading.setTextSize(22);
        heading.setTypeface(null, 1);
        form.addView(heading);

        TextView note = new TextView(this);
        note.setText("手机和电脑需连接同一可信 Wi-Fi。填入电脑显示的局域网地址，例如 http://192.168.1.20:8000。HTTP 联调不加密，只用于可信本地网络；公网请使用 HTTPS。登录后可使用现有管理页面和权限设置。API 密钥不会保存在手机端。");
        note.setTextColor(MUTED);
        note.setTextSize(14);
        note.setPadding(0, dp(12), 0, dp(16));
        form.addView(note);

        EditText address = new EditText(this);
        address.setSingleLine(true);
        address.setInputType(android.text.InputType.TYPE_CLASS_TEXT | android.text.InputType.TYPE_TEXT_VARIATION_URI);
        address.setHint("http://192.168.1.20:8000");
        address.setText(baseUri == null ? "" : baseUri.toString());
        address.setSelectAllOnFocus(true);
        form.addView(address, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(54)));

        TextView error = new TextView(this);
        error.setTextColor(Color.rgb(170, 55, 47));
        error.setTextSize(13);
        error.setPadding(0, dp(8), 0, dp(8));
        form.addView(error);

        Button connect = new Button(this);
        connect.setText("保存并连接");
        connect.setTextColor(Color.WHITE);
        connect.setBackgroundTintList(android.content.res.ColorStateList.valueOf(GREEN));
        connect.setOnClickListener(view -> {
            try {
                URI parsed = ServerAddress.parse(address.getText().toString());
                if (parsed.getScheme().equals("http")) {
                    new AlertDialog.Builder(this)
                            .setTitle("确认局域网 HTTP 联调")
                            .setMessage("管理员密码和会话会通过未加密的局域网传输。请只在你信任的家庭/开发 Wi-Fi 使用，不要在公共 Wi-Fi 或公网使用。")
                            .setNegativeButton("返回修改", null)
                            .setPositiveButton("我了解，连接", (dialog, which) -> saveAndConnect(parsed))
                            .show();
                } else {
                    saveAndConnect(parsed);
                }
            } catch (IllegalArgumentException exception) {
                error.setText(exception.getMessage());
            }
        });
        LinearLayout.LayoutParams buttonParams = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(50));
        buttonParams.topMargin = dp(8);
        form.addView(connect, buttonParams);
        content.addView(form, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
    }

    private void saveAndConnect(URI uri) {
        baseUri = uri;
        getSharedPreferences(PREFS, MODE_PRIVATE).edit().putString(SERVER_URL, uri.toString()).apply();
        connect(uri);
    }

    private void connect(URI uri) {
        if (content == null) return;
        if (webView != null) {
            content.removeView(webView);
            webView.stopLoading();
            webView.destroy();
        }
        status.setText("正在连接 · " + uri.getHost() + ":" + (uri.getPort() > 0 ? uri.getPort() : (uri.getScheme().equals("https") ? "443" : "80")));
        webView = new WebView(this);
        webView.setBackgroundColor(Color.rgb(246, 248, 245));
        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setDatabaseEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setSupportMultipleWindows(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        if (android.os.Build.VERSION.SDK_INT >= 26) settings.setSafeBrowsingEnabled(true);
        CookieManager cookies = CookieManager.getInstance();
        cookies.setAcceptCookie(true);
        cookies.setAcceptThirdPartyCookies(webView, false);

        webView.setWebChromeClient(new WebChromeClient() {
            @Override public void onProgressChanged(WebView view, int newProgress) {
                status.setText(newProgress >= 100 ? "已连接 · " + baseUri.getHost() : "正在连接 · " + newProgress + "%");
            }
        });
        webView.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                final URI target;
                try {
                    target = URI.create(request.getUrl().toString());
                } catch (IllegalArgumentException ignored) {
                    return true;
                }
                if (ServerAddress.sameOrigin(baseUri, target)) return false;
                Toast.makeText(MainActivity.this, "为保护管理员会话，首版只允许访问已配置的服务地址。", Toast.LENGTH_LONG).show();
                return true;
            }
            @Override public void onReceivedSslError(WebView view, SslErrorHandler handler, SslError error) {
                handler.cancel();
                showConnectionError("服务器 HTTPS 证书验证失败，已阻止连接。");
            }
            @Override public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request.isForMainFrame()) showConnectionError("无法连接电脑服务。请检查服务是否启动、手机与电脑是否在同一 Wi-Fi，以及地址和端口是否正确。");
            }
        });
        FrameLayout.LayoutParams params = new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT);
        content.addView(webView, params);
        webView.loadUrl(uri.toString());
    }

    private void showConnectionError(String message) {
        status.setText("连接失败");
        if (content == null || webView == null) return;
        content.removeView(webView);
        LinearLayout panel = new LinearLayout(this);
        panel.setOrientation(LinearLayout.VERTICAL);
        panel.setGravity(Gravity.CENTER);
        panel.setPadding(dp(28), dp(20), dp(28), dp(20));
        TextView detail = new TextView(this);
        detail.setText(message);
        detail.setTextColor(INK);
        detail.setTextSize(16);
        panel.addView(detail);
        Button retry = new Button(this);
        retry.setText("重试");
        retry.setOnClickListener(view -> connect(baseUri));
        panel.addView(retry);
        content.addView(panel, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
    }

    @Override public void onBackPressed() {
        if (webView != null && webView.canGoBack()) webView.goBack();
        else if (baseUri != null) showConnectionForm();
        else super.onBackPressed();
    }

    private int dp(int value) { return (int) (value * getResources().getDisplayMetrics().density + 0.5f); }
}
