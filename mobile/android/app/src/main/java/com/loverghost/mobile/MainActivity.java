package com.loverghost.mobile;

import android.app.Activity;
import android.graphics.Color;
import android.graphics.Typeface;
import android.os.Build;
import android.os.Bundle;
import android.text.Editable;
import android.text.InputType;
import android.text.SpannableString;
import android.text.Spanned;
import android.text.style.ForegroundColorSpan;
import android.text.style.RelativeSizeSpan;
import android.text.TextWatcher;
import android.view.Gravity;
import android.view.Menu;
import android.view.MenuItem;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowManager;
import android.widget.EditText;
import android.widget.ArrayAdapter;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import androidx.appcompat.app.AlertDialog;

import com.google.android.material.appbar.MaterialToolbar;
import com.google.android.material.button.MaterialButton;
import com.google.android.material.card.MaterialCardView;
import com.google.android.material.dialog.MaterialAlertDialogBuilder;
import com.google.android.material.progressindicator.LinearProgressIndicator;
import com.google.android.material.switchmaterial.SwitchMaterial;
import com.google.android.material.textfield.TextInputEditText;
import com.google.android.material.textfield.TextInputLayout;
import com.google.android.material.textfield.MaterialAutoCompleteTextView;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.net.URI;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Iterator;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.function.Consumer;

/** Native status, permissions and memory controls. Daily conversation remains in WeChat. */
public final class MainActivity extends Activity {
    private static final String PREFS = "loverghost_mobile";
    private static final String SERVER_URL = "server_url";
    private static final int BG = Color.rgb(9, 12, 24);
    private static final int SURFACE = Color.rgb(18, 24, 42);
    private static final int SURFACE_CONTAINER = Color.rgb(25, 33, 58);
    private static final int PRIMARY = Color.rgb(185, 195, 255);
    private static final int SECONDARY = Color.rgb(152, 220, 203);
    private static final int TEXT = Color.rgb(242, 243, 255);
    private static final int MUTED = Color.rgb(177, 184, 208);
    private static final int OUTLINE = Color.rgb(60, 70, 102);
    private static final int SUCCESS = Color.rgb(105, 214, 183);
    private static final String[] CATEGORY_IDS = {
            "cognitive_research", "cognitive_share", "learning_practice",
            "world_followup", "intention_reminder", "memory_consolidation",
            "conversation_followup", "calendar_reminder", "weekly_digest"
    };
    private static final String[] CATEGORY_NAMES = {
            "自主研究", "分享发现", "技能练习", "生活跟进", "意图提醒", "记忆整理",
            "聊天后关心", "日程微信提醒", "具身智能周报"
    };

    private final ExecutorService io = Executors.newSingleThreadExecutor();
    private final Map<String, SwitchMaterial> serverSwitches = new HashMap<>();
    private final Map<String, SwitchMaterial> profileSwitches = new HashMap<>();
    private final Map<SwitchMaterial, Boolean> switchAvailability = new HashMap<>();
    private final Set<String> serverDraftCategories = new HashSet<>();
    private final Set<String> profileDraftCategories = new HashSet<>();
    private AdminApiClient api;
    private URI baseUri;
    private Screen screen = Screen.CONNECT;
    private Screen screenBeforeConnect = Screen.CONNECT;
    private LinearLayout root;
    private FrameLayout body;
    private LinearProgressIndicator progress;
    private MaterialButton savePermissionsButton;
    private MaterialButton saveWeeklyDigestButton;
    private LinearLayout weeklySaveBar;
    private ScrollView dashboardScroll;
    private JSONObject overviewSnapshot;
    private JSONObject serverPolicySnapshot;
    private JSONObject profileSnapshot;
    private JSONObject weeklyDigestSnapshot;
    private SwitchMaterial weeklyDigestEnabledSwitch;
    private SwitchMaterial weeklyDigestAutoSendSwitch;
    private TextInputEditText weeklyDigestTopicInput;
    private TextInputEditText weeklyDigestTimeInput;
    private MaterialAutoCompleteTextView weeklyDigestWeekdayInput;
    private boolean memoryExpanded;
    private boolean permissionDirty;
    private boolean serverDirty;
    private boolean profileDirty;
    private boolean weeklyDigestDirty;
    private boolean busy;
    private String memoryQuery = "";
    private String lastError;
    private int pendingDashboardScrollY;

    private enum Screen { CONNECT, LOGIN, DASHBOARD }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        configureEdgeToEdge();
        api = new AdminApiClient(null);
        baseUri = readSavedUri();
        if (baseUri == null) showConnectionForm(false);
        else {
            api.setBaseUri(baseUri);
            showLogin(null);
        }
    }

    private void configureEdgeToEdge() {
        Window window = getWindow();
        window.setStatusBarColor(Color.TRANSPARENT);
        window.setNavigationBarColor(Color.TRANSPARENT);
        window.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
        window.addFlags(WindowManager.LayoutParams.FLAG_DRAWS_SYSTEM_BAR_BACKGROUNDS);
        if (Build.VERSION.SDK_INT >= 29) {
            window.setNavigationBarContrastEnforced(false);
            window.setStatusBarContrastEnforced(false);
        }
        getWindow().getDecorView().setSystemUiVisibility(
                View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                        | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                        | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
        );
    }

    private URI readSavedUri() {
        String saved = getSharedPreferences(PREFS, MODE_PRIVATE).getString(SERVER_URL, "");
        if (saved.isEmpty()) return null;
        try { return ServerAddress.parse(saved); }
        catch (IllegalArgumentException ignored) { return null; }
    }

    private LinearLayout beginScreen(String title, boolean showDashboardActions) {
        screen = title.equals("连接服务器") ? Screen.CONNECT
                : title.equals("管理员登录") ? Screen.LOGIN : Screen.DASHBOARD;
        root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(BG);
        root.setFocusableInTouchMode(true);
        root.setOnApplyWindowInsetsListener((view, insets) -> {
            int left = insets.getSystemWindowInsetLeft();
            int top = insets.getSystemWindowInsetTop();
            int right = insets.getSystemWindowInsetRight();
            int bottom = insets.getSystemWindowInsetBottom();
            if (Build.VERSION.SDK_INT >= 28 && insets.getDisplayCutout() != null) {
                left = Math.max(left, insets.getDisplayCutout().getSafeInsetLeft());
                top = Math.max(top, insets.getDisplayCutout().getSafeInsetTop());
                right = Math.max(right, insets.getDisplayCutout().getSafeInsetRight());
                bottom = Math.max(bottom, insets.getDisplayCutout().getSafeInsetBottom());
            }
            view.setPadding(left, top, right, bottom);
            return insets;
        });

        MaterialToolbar toolbar = new MaterialToolbar(this);
        toolbar.setBackgroundColor(SURFACE);
        toolbar.setTitleTextColor(TEXT);
        toolbar.setTitle(title);
        toolbar.setSubtitleTextColor(MUTED);
        toolbar.setElevation(dp(2));
        toolbar.setMinimumHeight(dp(64));
        if (showDashboardActions) {
            toolbar.setSubtitle(baseUri == null ? "" : baseUri.getHost());
            toolbar.getMenu().clear();
            addToolbarAction(toolbar.getMenu(), "刷新", R.drawable.ic_refresh, 1);
            addToolbarAction(toolbar.getMenu(), "切换服务器", R.drawable.ic_settings, 2);
            addToolbarAction(toolbar.getMenu(), "退出登录", R.drawable.ic_logout, 3);
            toolbar.setOnMenuItemClickListener(item -> {
                if (item.getItemId() == 1) refreshDashboard();
            else if (item.getItemId() == 2) requestServerSwitch();
                else if (item.getItemId() == 3) logout();
                return true;
            });
        } else if (title.equals("管理员登录") || title.equals("连接服务器")) {
            if (title.equals("管理员登录")) toolbar.setSubtitle(baseUri == null ? "" : baseUri.getHost());
            if (screenBeforeConnect == Screen.DASHBOARD && api != null && api.hasSession()) {
                toolbar.setNavigationIcon(android.R.drawable.ic_media_previous);
                toolbar.setNavigationContentDescription("返回控制中心");
                toolbar.setNavigationOnClickListener(v -> returnFromConnection());
            }
        }
        root.addView(toolbar, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(64)));
        progress = new LinearProgressIndicator(this);
        progress.setIndeterminate(true);
        progress.setVisibility(View.GONE);
        root.addView(progress, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(3)));
        body = new FrameLayout(this);
        root.addView(body, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, 0, 1));
        setContentView(root);
        return root;
    }

    private void addToolbarAction(Menu menu, String title, int icon, int id) {
        MenuItem item = menu.add(Menu.NONE, id, id, title);
        item.setIcon(icon);
        item.setShowAsAction(MenuItem.SHOW_AS_ACTION_ALWAYS);
    }

    private URI parseSavedOrBlank() { return baseUri; }

    private void showConnectionForm(boolean fromDashboard) {
        if (fromDashboard) screenBeforeConnect = Screen.DASHBOARD;
        else if (screen != Screen.DASHBOARD) screenBeforeConnect = Screen.CONNECT;
        beginScreen("连接服务器", false);
        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        LinearLayout page = pageColumn();
        ImageView mark = new ImageView(this);
        mark.setImageResource(R.drawable.loverghost_icon);
        mark.setContentDescription("LoverGhost 标志");
        LinearLayout.LayoutParams markParams = new LinearLayout.LayoutParams(dp(78), dp(78));
        markParams.gravity = Gravity.CENTER_HORIZONTAL;
        markParams.topMargin = dp(28);
        markParams.bottomMargin = dp(20);
        page.addView(mark, markParams);
        page.addView(heading("连接你的 LoverGhost"));
        page.addView(paragraph("先连接本地电脑进行最后一轮联调。部署到服务器后，可在这里改为 HTTPS 服务地址。"));

        MaterialCardView card = card();
        LinearLayout fields = cardColumn(card);
        fields.addView(label("服务地址"));
        TextInputLayout urlBox = inputBox("例如 http://192.168.1.20:8000");
        TextInputEditText urlInput = new TextInputEditText(urlBox.getContext());
        urlInput.setSingleLine(true);
        urlInput.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        URI current = parseSavedOrBlank();
        if (current != null) urlInput.setText(current.toString());
        urlBox.addView(urlInput);
        fields.addView(urlBox);
        fields.addView(paragraph("HTTP 仅支持本机或私有局域网地址，供可信网络调试；正式服务器请使用 HTTPS。"));
        TextView error = paragraph(lastError == null ? "" : lastError);
        error.setTextColor(getColor(R.color.lg_error));
        fields.addView(error);
        MaterialButton connectButton = button("保存并继续", true);
        connectButton.setOnClickListener(v -> {
            String raw = urlInput.getText() == null ? "" : urlInput.getText().toString();
            try {
                URI parsed = ServerAddress.parse(raw);
                if ("http".equals(parsed.getScheme())) {
                    new MaterialAlertDialogBuilder(this)
                            .setTitle("确认本地 HTTP 联调")
                            .setMessage("登录信息会在本地 Wi-Fi 上传输。仅在可信网络使用；连接公网服务器时请改用 HTTPS。")
                            .setNegativeButton("返回修改", null)
                            .setPositiveButton("确认连接", (dialog, which) -> saveAndConnect(parsed))
                            .show();
                } else saveAndConnect(parsed);
            } catch (IllegalArgumentException exception) {
                error.setText(exception.getMessage());
            }
        });
        fields.addView(connectButton);
        page.addView(card);
        scroll.addView(page);
        body.addView(scroll);
        lastError = null;
    }

    private void saveAndConnect(URI uri) {
        boolean sameServer = baseUri != null && ServerAddress.sameOrigin(baseUri, uri);
        baseUri = uri;
        getSharedPreferences(PREFS, MODE_PRIVATE).edit().putString(SERVER_URL, uri.toString()).apply();
        api.setBaseUri(uri);
        if (sameServer && api.hasSession()) loadDashboard();
        else showLogin(null);
    }

    private void returnFromConnection() {
        if (api != null && api.hasSession()) renderDashboard();
        else showLogin(null);
    }

    private void showLogin(String message) {
        if (baseUri == null) { showConnectionForm(false); return; }
        beginScreen("管理员登录", false);
        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        LinearLayout page = pageColumn();
        ImageView mark = new ImageView(this);
        mark.setImageResource(R.drawable.loverghost_icon);
        mark.setContentDescription("LoverGhost 标志");
        LinearLayout.LayoutParams markParams = new LinearLayout.LayoutParams(dp(78), dp(78));
        markParams.gravity = Gravity.CENTER_HORIZONTAL;
        markParams.topMargin = dp(32);
        markParams.bottomMargin = dp(20);
        page.addView(mark, markParams);
        page.addView(heading("管理控制中心"));
        page.addView(paragraph("聊天继续在微信里。这里用于查看运行状态、管理权限和整理当前记忆。"));
        MaterialCardView card = card();
        LinearLayout fields = cardColumn(card);
        fields.addView(label("管理员密码"));
        TextInputLayout passwordBox = inputBox("输入管理员密码");
        passwordBox.setEndIconMode(TextInputLayout.END_ICON_PASSWORD_TOGGLE);
        TextInputEditText password = new TextInputEditText(passwordBox.getContext());
        password.setSingleLine(true);
        password.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        passwordBox.addView(password);
        fields.addView(passwordBox);
        if (message != null) {
            TextView error = paragraph(message);
            error.setTextColor(getColor(R.color.lg_error));
            fields.addView(error);
        }
        MaterialButton loginButton = button("进入控制中心", true);
        loginButton.setOnClickListener(v -> {
            String secret = password.getText() == null ? "" : password.getText().toString();
            password.setText("");
            if (secret.isEmpty()) {
                passwordBox.setError("请输入管理员密码");
                return;
            }
            JSONObject request = new JSONObject();
            try { request.put("password", secret); }
            catch (JSONException exception) { showError(exception.getMessage()); return; }
            passwordBox.setError(null);
            perform(() -> api.authenticate(request), response -> loadDashboard());
        });
        fields.addView(loginButton);
        MaterialButton changeServer = button("更换连接地址", false);
        changeServer.setOnClickListener(v -> showConnectionForm(false));
        fields.addView(changeServer);
        page.addView(card);
        scroll.addView(page);
        body.addView(scroll);
    }

    private void loadDashboard() {
        if (api == null || !api.hasSession()) { showLogin("登录已失效，请重新登录。"); return; }
        perform(() -> {
            JSONObject result = new JSONObject();
            result.put("overview", api.get("/v1/admin/overview"));
            result.put("server_policy", api.get("/v1/admin/server-policy"));
            result.put("profile", api.get("/v1/admin/autonomy-profile"));
            result.put("weekly_digest", api.get("/v1/admin/weekly-digest"));
            return result;
        }, result -> {
            overviewSnapshot = result.optJSONObject("overview");
            serverPolicySnapshot = result.optJSONObject("server_policy");
            profileSnapshot = result.optJSONObject("profile");
            weeklyDigestSnapshot = result.optJSONObject("weekly_digest");
            resetPermissionDrafts();
            renderDashboard();
        });
    }

    private void refreshDashboard() {
        if (hasUnsavedChanges()) {
            new MaterialAlertDialogBuilder(this)
                    .setTitle("设置尚未保存")
                    .setMessage("刷新会丢弃当前尚未保存的权限或周报设置。")
                    .setNegativeButton("继续编辑", null)
                    .setPositiveButton("放弃并刷新", (dialog, which) -> {
                        resetPermissionDrafts();
                        refreshDashboardNow();
                    }).show();
            return;
        }
        refreshDashboardNow();
    }

    private void refreshDashboardNow() {
        pendingDashboardScrollY = dashboardScroll == null ? 0 : dashboardScroll.getScrollY();
        loadDashboard();
    }

    private void renderDashboard() {
        if (overviewSnapshot == null || serverPolicySnapshot == null || profileSnapshot == null) {
            loadDashboard();
            return;
        }
        beginScreen("LoverGhost", true);
        root.setBackgroundColor(BG);
        dashboardScroll = new ScrollView(this);
        dashboardScroll.setFillViewport(false);
        dashboardScroll.setClipToPadding(false);
        LinearLayout content = pageColumn();
        JSONObject management = overviewSnapshot.optJSONObject("management");
        renderStatusHero(content, management);
        renderStats(content, management);
        renderRuntimeDetails(content, management);
        renderWeeklyDigest(content);
        renderPermissions(content);
        renderCurrentMemory(content);
        TextView footer = paragraph("会话仅保存在本次运行内；密码和管理员 Cookie 不会写入手机存储。日常交流仍由个人微信承担。\n服务器：" + (baseUri == null ? "未连接" : baseUri.getHost()));
        footer.setPadding(dp(5), dp(12), dp(5), dp(22));
        content.addView(footer);
        dashboardScroll.addView(content);
        body.addView(dashboardScroll, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        int restoreY = pendingDashboardScrollY;
        pendingDashboardScrollY = 0;
        dashboardScroll.post(() -> dashboardScroll.scrollTo(0, restoreY));
        savePermissionsButton = button("保存权限变更", true);
        savePermissionsButton.setVisibility(permissionDirty ? View.VISIBLE : View.GONE);
        savePermissionsButton.setOnClickListener(v -> confirmPermissionSave());
        LinearLayout saveBar = new LinearLayout(this);
        saveBar.setPadding(dp(16), dp(8), dp(16), dp(8));
        saveBar.setBackgroundColor(SURFACE);
        saveBar.addView(savePermissionsButton, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(52)));
        root.addView(saveBar, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        saveWeeklyDigestButton = button("保存周报计划", true);
        saveWeeklyDigestButton.setVisibility(weeklyDigestDirty ? View.VISIBLE : View.GONE);
        saveWeeklyDigestButton.setOnClickListener(v -> confirmWeeklyDigestSave());
        weeklySaveBar = new LinearLayout(this);
        weeklySaveBar.setPadding(dp(16), dp(4), dp(16), dp(4));
        weeklySaveBar.setBackgroundColor(SURFACE);
        weeklySaveBar.setVisibility(weeklyDigestDirty ? View.VISIBLE : View.GONE);
        weeklySaveBar.addView(saveWeeklyDigestButton, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(48)));
        root.addView(weeklySaveBar, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        if (memoryExpanded) loadMemoryData(memoryQuery);
    }

    private void renderStatusHero(LinearLayout content, JSONObject management) {
        MaterialCardView hero = card();
        hero.setCardBackgroundColor(SURFACE_CONTAINER);
        hero.setStrokeColor(PRIMARY);
        LinearLayout column = cardColumn(hero);
        LinearLayout identity = new LinearLayout(this);
        identity.setGravity(Gravity.CENTER_VERTICAL);
        ImageView icon = new ImageView(this);
        icon.setImageResource(R.drawable.loverghost_icon);
        icon.setContentDescription("LoverGhost");
        identity.addView(icon, new LinearLayout.LayoutParams(dp(48), dp(48)));
        LinearLayout names = new LinearLayout(this);
        names.setOrientation(LinearLayout.VERTICAL);
        names.setPadding(dp(12), 0, 0, 0);
        names.addView(label("数字伙伴 · 控制中心"));
        names.addView(paragraph("状态统计与权限管理"));
        identity.addView(names, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1));
        TextView state = label("● " + statusLabel(overviewSnapshot.optString("status", "degraded")));
        state.setTextColor(overviewSnapshot.optString("status").equals("ready") ? SUCCESS : getColor(R.color.lg_error));
        identity.addView(state);
        column.addView(identity);
        TextView model = paragraph(modelLabel(management));
        model.setPadding(0, dp(14), 0, 0);
        column.addView(model);
        content.addView(hero);
    }

    private void renderStats(LinearLayout content, JSONObject management) {
        JSONArray budgets = overviewSnapshot.optJSONArray("budgets");
        JSONObject monthBudget = findBudget(budgets, "month");
        JSONObject dayBudget = findBudget(budgets, "day");
        List<String[]> stats = Arrays.asList(
                new String[]{"运行时间", formatDuration(management.optLong("runtime_seconds", 0))},
                new String[]{"长期记忆", String.valueOf(management.optInt("active_memory_count", 0))},
                new String[]{"持续意图", String.valueOf(management.optInt("active_intention_count", 0))},
                new String[]{"本月模型费用", money(monthBudget.optLong("used_micro", 0)) + " / " + money(monthBudget.optLong("effective_limit_micro", 0))},
                new String[]{"今日模型费用", money(dayBudget.optLong("used_micro", 0)) + " / " + money(dayBudget.optLong("effective_limit_micro", 0))},
                new String[]{"数据版本", "v" + overviewSnapshot.optInt("schema_version", 0)}
        );
        for (int i = 0; i < stats.size(); i += 2) {
            LinearLayout row = new LinearLayout(this);
            row.setOrientation(LinearLayout.HORIZONTAL);
            row.setPadding(0, dp(4), 0, dp(4));
            row.addView(statCard(stats.get(i)[0], stats.get(i)[1]), weightedParams(1, dp(88), dp(5)));
            if (i + 1 < stats.size()) row.addView(statCard(stats.get(i + 1)[0], stats.get(i + 1)[1]), weightedParams(1, dp(88), dp(5)));
            content.addView(row);
        }
    }

    private MaterialCardView statCard(String title, String value) {
        MaterialCardView card = card();
        card.setCardBackgroundColor(SURFACE);
        LinearLayout column = cardColumn(card);
        column.setGravity(Gravity.CENTER_VERTICAL);
        column.addView(paragraph(title));
        TextView amount = label(value);
        amount.setTextSize(19);
        amount.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        amount.setPadding(0, dp(4), 0, 0);
        amount.setMaxLines(1);
        amount.setEllipsize(android.text.TextUtils.TruncateAt.END);
        column.addView(amount);
        return card;
    }

    private void renderRuntimeDetails(LinearLayout content, JSONObject management) {
        MaterialCardView card = sectionCard("运行状态", "Worker、微信通道和本月预算的实时快照");
        LinearLayout column = cardColumn(card);
        String workerState = management.optString("autonomy_worker_state", "stopped");
        addDetail(column, "自主循环", workerState.equals("running") ? "运行中" : workerState.equals("degraded") ? "异常降级" : "已停止");
        addDetail(column, "最近成功 tick", displayTime(management.optString("autonomy_worker_last_success_at", "")));
        addDetail(column, "累计运行轮次", String.valueOf(management.optInt("autonomy_worker_total_ticks", 0)));
        addDetail(column, "连续失败", String.valueOf(management.optInt("autonomy_worker_consecutive_failures", 0)));
        addDetail(column, "微信通道", management.optBoolean("wechat_connected") ? "已连接" : management.optBoolean("wechat_credentials_file_present") ? "凭据已配置" : "未连接");
        addDetail(column, "自主外发", management.optBoolean("wechat_proactive_enabled") ? "服务端已开启" : "关闭");
        addDetail(column, "学习执行", management.optBoolean("learning_enabled") ? "服务端已开启" : "关闭");
        content.addView(card);
    }

    private void renderWeeklyDigest(LinearLayout content) {
        MaterialCardView card = sectionCard(
                "每周机器人与具身智能周报",
                "按所选时区汇总公开来源；保存设置不会触发搜索或模型调用。"
        );
        LinearLayout column = cardColumn(card);
        JSONObject config = weeklyDigestSnapshot == null
                ? new JSONObject() : weeklyDigestSnapshot.optJSONObject("config");
        if (config == null) config = new JSONObject();
        weeklyDigestEnabledSwitch = permissionSwitch(
                "启用每周整理",
                "启用后需要联网搜索、网页读取、周报类别和模型预算权限。",
                config.optBoolean("enabled"), true
        );
        column.addView(weeklyDigestEnabledSwitch);
        weeklyDigestAutoSendSwitch = permissionSwitch(
                "自动发送到我的微信",
                "关闭时只生成并保存在管理记录；发送还受两层类别授权和消息频控约束。",
                config.optBoolean("auto_send"), config.optBoolean("enabled")
        );
        column.addView(weeklyDigestAutoSendSwitch);
        weeklyDigestEnabledSwitch.setOnCheckedChangeListener((button, checked) -> {
            if (!checked && weeklyDigestAutoSendSwitch.isChecked()) {
                weeklyDigestAutoSendSwitch.setChecked(false);
            }
            updateWeeklyAutoSendAvailability();
            markWeeklyDigestDirty();
        });
        weeklyDigestAutoSendSwitch.setOnCheckedChangeListener((button, checked) -> markWeeklyDigestDirty());

        TextInputLayout topicBox = inputBox("周报主题");
        weeklyDigestTopicInput = new TextInputEditText(topicBox.getContext());
        weeklyDigestTopicInput.setSingleLine(true);
        weeklyDigestTopicInput.setText(config.optString("topic", "机器人、具身智能与人形机器人发展"));
        topicBox.addView(weeklyDigestTopicInput);
        column.addView(topicBox);
        weeklyDigestTopicInput.addTextChangedListener(weeklyTextWatcher());

        String[] dayNames = {"星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"};
        TextInputLayout weekdayBox = inputBox("每周几运行");
        weeklyDigestWeekdayInput = new MaterialAutoCompleteTextView(this);
        weeklyDigestWeekdayInput.setAdapter(new ArrayAdapter<>(this, android.R.layout.simple_list_item_1, dayNames));
        int weekday = Math.max(0, Math.min(6, config.optInt("weekday", 0)));
        weeklyDigestWeekdayInput.setText(dayNames[weekday], false);
        weekdayBox.addView(weeklyDigestWeekdayInput);
        column.addView(weekdayBox);
        weeklyDigestWeekdayInput.setOnItemClickListener((parent, view, position, id) -> markWeeklyDigestDirty());

        TextInputLayout timeBox = inputBox("本地时间（24 小时制）");
        weeklyDigestTimeInput = new TextInputEditText(timeBox.getContext());
        weeklyDigestTimeInput.setSingleLine(true);
        weeklyDigestTimeInput.setInputType(InputType.TYPE_CLASS_DATETIME | InputType.TYPE_DATETIME_VARIATION_TIME);
        weeklyDigestTimeInput.setText(config.optString("local_time", "09:00"));
        timeBox.addView(weeklyDigestTimeInput);
        column.addView(timeBox);
        weeklyDigestTimeInput.addTextChangedListener(weeklyTextWatcher());
        addDetail(column, "时区", config.optString("timezone_name", "Asia/Hong_Kong"));

        JSONArray reports = weeklyDigestSnapshot == null ? null : weeklyDigestSnapshot.optJSONArray("reports");
        if (reports != null && reports.length() > 0) {
            JSONObject latest = reports.optJSONObject(0);
            if (latest != null) {
                String state = latest.optString("status", "unknown");
                String delivery = latest.optString("delivery_status", "not_requested");
                addDetail(column, "最近一次", latest.optString("period_start", "") + " 至 "
                        + latest.optString("period_end", "") + " · " + digestStateLabel(state));
                addDetail(column, "微信投递", digestDeliveryLabel(delivery));
                String error = latest.optString("error_code", "");
                if (!error.isEmpty() && !error.equals("null")) addDetail(column, "状态说明", error);
            }
        } else {
            addDetail(column, "最近一次", "尚无周报记录");
        }
        content.addView(card);
    }

    private TextWatcher weeklyTextWatcher() {
        return new TextWatcher() {
            @Override public void beforeTextChanged(CharSequence s, int start, int count, int after) { }
            @Override public void onTextChanged(CharSequence s, int start, int before, int count) { markWeeklyDigestDirty(); }
            @Override public void afterTextChanged(Editable s) { }
        };
    }

    private void updateWeeklyAutoSendAvailability() {
        if (weeklyDigestAutoSendSwitch != null && weeklyDigestEnabledSwitch != null) {
            boolean enabled = weeklyDigestEnabledSwitch.isChecked();
            switchAvailability.put(weeklyDigestAutoSendSwitch, enabled);
            weeklyDigestAutoSendSwitch.setEnabled(enabled);
        }
    }

    private void markWeeklyDigestDirty() {
        weeklyDigestDirty = true;
        if (weeklySaveBar != null) weeklySaveBar.setVisibility(View.VISIBLE);
        if (saveWeeklyDigestButton != null) {
            saveWeeklyDigestButton.setVisibility(View.VISIBLE);
            saveWeeklyDigestButton.setEnabled(!busy);
        }
    }

    private void confirmWeeklyDigestSave() {
        if (!weeklyDigestDirty || weeklyDigestSnapshot == null) return;
        JSONObject previous = weeklyDigestSnapshot.optJSONObject("config");
        if (previous == null) previous = new JSONObject();
        boolean enablingSchedule = !previous.optBoolean("enabled")
                && weeklyDigestEnabledSwitch.isChecked();
        boolean enablingSend = !previous.optBoolean("auto_send")
                && weeklyDigestAutoSendSwitch.isChecked();
        Runnable save = this::saveWeeklyDigest;
        if (enablingSchedule || enablingSend) {
            new MaterialAlertDialogBuilder(this)
                    .setTitle("确认周报设置")
                    .setMessage("启用后会在设定时间搜索并读取公开网页，再使用 DeepSeek 整理，费用受服务器预算限制。自动发微信还要求服务器和个人两层周报权限、微信通道及主动发送开关均已开启。")
                    .setNegativeButton("继续检查", null)
                    .setPositiveButton("保存设置", (dialog, which) -> save.run())
                    .show();
        } else save.run();
    }

    private void saveWeeklyDigest() {
        String topic = weeklyDigestTopicInput.getText() == null
                ? "" : weeklyDigestTopicInput.getText().toString().trim();
        String localTime = weeklyDigestTimeInput.getText() == null
                ? "" : weeklyDigestTimeInput.getText().toString().trim();
        String[] dayNames = {"星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"};
        String selectedDay = weeklyDigestWeekdayInput.getText() == null
                ? "" : weeklyDigestWeekdayInput.getText().toString();
        int weekday = Arrays.asList(dayNames).indexOf(selectedDay);
        if (topic.length() < 4 || topic.length() > 200) {
            showToast("周报主题需要为 4 到 200 个字符。");
            return;
        }
        if (!localTime.matches("^(?:[01]\\d|2[0-3]):[0-5]\\d$")) {
            showToast("时间请使用 24 小时制，例如 09:00。");
            return;
        }
        if (weekday < 0) {
            showToast("请选择周报运行日期。");
            return;
        }
        try {
            JSONObject config = new JSONObject(weeklyDigestSnapshot.optJSONObject("config").toString());
            boolean enabled = weeklyDigestEnabledSwitch.isChecked();
            config.put("enabled", enabled);
            config.put("auto_send", enabled && weeklyDigestAutoSendSwitch.isChecked());
            config.put("topic", topic);
            config.put("weekday", weekday);
            config.put("local_time", localTime);
            JSONObject payload = new JSONObject();
            payload.put("revision", weeklyDigestSnapshot.optInt("revision"));
            payload.put("config", config);
            perform(() -> api.put("/v1/admin/weekly-digest", payload), result -> {
                weeklyDigestSnapshot = result;
                weeklyDigestDirty = false;
                pendingDashboardScrollY = dashboardScroll == null ? 0 : dashboardScroll.getScrollY();
                renderDashboard();
                showToast("周报计划已保存。");
            });
        } catch (Exception exception) {
            showError(exception.getMessage());
        }
    }

    private String digestStateLabel(String state) {
        switch (state) {
            case "ready": return "已生成";
            case "blocked": return "权限或数据不足";
            case "failed": return "失败";
            case "unknown": return "结果未知，未自动重试";
            case "invalidated": return "来源已删除，报告失效";
            case "running": return "执行中";
            default: return state;
        }
    }

    private String digestDeliveryLabel(String state) {
        switch (state) {
            case "pending": return "等待发送";
            case "sent": return "已发送";
            case "unknown": return "投递结果未知";
            case "failed": return "发送失败";
            case "cancelled": return "已取消";
            default: return "未启用自动发送";
        }
    }

    private void renderPermissions(LinearLayout content) {
        MaterialCardView serverCard = sectionCard("服务器权限上限", "这些开关决定服务端最多允许 LoverGhost 使用哪些能力。");
        LinearLayout server = cardColumn(serverCard);
        JSONObject policy = serverPolicySnapshot.optJSONObject("policy");
        JSONObject caps = serverPolicySnapshot.optJSONObject("capabilities");
        serverSwitches.clear();
        profileSwitches.clear();
        switchAvailability.clear();
        addServerSwitch(server, "full_context_access_enabled", "完整上下文", "允许在授权范围内检索完整上下文。", policy.optBoolean("full_context_access_enabled"), true, false);
        addServerSwitch(server, "autonomy_enabled", "持续自主循环", "调度已授权的学习、跟进、整理与主动交流候选。", policy.optBoolean("autonomy_enabled"), true, true);
        addServerSwitch(server, "learning_enabled", "自主学习", "允许执行受预算和频次限制的学习任务。", policy.optBoolean("learning_enabled"), true, true);
        addServerSwitch(server, "web_read_enabled", "联网读取", "允许从许可来源读取公开网页。", policy.optBoolean("web_read_enabled"), true, true);
        boolean searchAvailable = caps != null && caps.optBoolean("brave_search_key_available");
        addServerSwitch(server, "web_search_enabled", "联网搜索", searchAvailable ? "允许使用已配置的搜索服务发现资料。" : "需要先在电脑服务端配置搜索密钥。", policy.optBoolean("web_search_enabled"), searchAvailable, true);
        boolean wechatAvailable = caps != null && caps.optBoolean("wechat_credentials_available");
        addServerSwitch(server, "wechat_enabled", "微信通道", wechatAvailable ? "允许使用已连接的个人微信机器人。" : "需要先在电脑服务端完成微信绑定。", policy.optBoolean("wechat_enabled"), wechatAvailable, true);
        addServerSwitch(server, "wechat_proactive_enabled", "微信主动发送", "通过微信发送经策略筛选的主动消息；受频率、静默时间和预算约束。", policy.optBoolean("wechat_proactive_enabled"), wechatAvailable && policy.optBoolean("wechat_enabled"), true);
        addSubheading(server, "服务器允许的行为类别");
        JSONArray allowed = policy.optJSONArray("allowed_categories");
        serverDraftCategories.clear();
        for (int i = 0; i < CATEGORY_IDS.length; i++) {
            String id = CATEGORY_IDS[i];
            if (contains(allowed, id)) serverDraftCategories.add(id);
            addCategorySwitch(server, false, id, CATEGORY_NAMES[i], contains(allowed, id), true);
        }
        content.addView(serverCard);

        MaterialCardView personalCard = sectionCard("我的自主权限", "个人授权始终受上面的服务器权限上限约束。");
        LinearLayout personal = cardColumn(personalCard);
        profileSwitches.clear();
        JSONObject profile = profileSnapshot.optJSONObject("profile");
        JSONObject limits = profileSnapshot.optJSONObject("limits");
        JSONArray personalAllowed = profile.optJSONArray("allowed_categories");
        JSONArray ceilingAllowed = limits.optJSONArray("allowed_categories");
        profileDraftCategories.clear();
        for (int i = 0; i < CATEGORY_IDS.length; i++) {
            String id = CATEGORY_IDS[i];
            if (contains(personalAllowed, id)) profileDraftCategories.add(id);
        }
        addProfileSwitch(personal, "autonomy_enabled", "允许自主行动", "授权个人策略启用持续自主循环。", profile.optBoolean("autonomy_enabled"), limits.optBoolean("autonomy_ceiling_enabled"));
        addProfileSwitch(personal, "wechat_proactive_enabled", "允许主动微信联系我", "个人授权开启后，仍需服务器微信主动发送开关同时开启。", profile.optBoolean("wechat_proactive_enabled"), limits.optBoolean("wechat_proactive_available"));
        addSubheading(personal, "我允许的行为类别");
        for (int i = 0; i < CATEGORY_IDS.length; i++) {
            String id = CATEGORY_IDS[i];
            boolean canEnable = contains(ceilingAllowed, id) && contains(allowed, id);
            addCategorySwitch(personal, true, id, CATEGORY_NAMES[i], contains(personalAllowed, id), canEnable);
        }
        int dailyMessages = limits.optInt("max_nonessential_messages_daily", 0);
        int interval = limits.optInt("minimum_interval_floor", 0);
        TextView boundary = paragraph("当前上限：每天最多 " + dailyMessages + " 条非必要主动消息 · 最短间隔 " + interval + " 分钟 · 免打扰 " + limits.optString("quiet_start", "--:--") + "–" + limits.optString("quiet_end", "--:--"));
        boundary.setPadding(0, dp(8), 0, 0);
        personal.addView(boundary);
        content.addView(personalCard);
    }

    private void renderCurrentMemory(LinearLayout content) {
        MaterialCardView memoryCard = sectionCard("当前记忆", "查看、确认、更正、归并或删除记忆。");
        LinearLayout column = cardColumn(memoryCard);
        MaterialButton expand = new MaterialButton(this);
        expand.setText(memoryExpanded ? "收起记忆管理" : "展开记忆管理");
        expand.setIconResource(memoryExpanded ? R.drawable.ic_expand_less : R.drawable.ic_expand_more);
        expand.setIconTint(android.content.res.ColorStateList.valueOf(PRIMARY));
        expand.setIconGravity(MaterialButton.ICON_GRAVITY_END);
        expand.setTextColor(TEXT);
        expand.setBackgroundTintList(android.content.res.ColorStateList.valueOf(SURFACE_CONTAINER));
        expand.setMinHeight(dp(48));
        column.addView(expand);
        LinearLayout panel = new LinearLayout(this);
        panel.setOrientation(LinearLayout.VERTICAL);
        panel.setTag("memory_panel");
        panel.setVisibility(memoryExpanded ? View.VISIBLE : View.GONE);
        LinearLayout.LayoutParams panelParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        panelParams.topMargin = dp(10);
        column.addView(panel, panelParams);
        expand.setOnClickListener(v -> {
            memoryExpanded = !memoryExpanded;
            expand.setText(memoryExpanded ? "收起记忆管理" : "展开记忆管理");
            expand.setIconResource(memoryExpanded ? R.drawable.ic_expand_less : R.drawable.ic_expand_more);
            panel.setVisibility(memoryExpanded ? View.VISIBLE : View.GONE);
            if (memoryExpanded) {
                buildMemoryControls(panel);
                loadMemoryData(memoryQuery);
            }
        });
        if (memoryExpanded) buildMemoryControls(panel);
        content.addView(memoryCard);
    }

    private void buildMemoryControls(LinearLayout panel) {
        TextInputLayout searchBox = inputBox("搜索记忆关键词");
        TextInputEditText query = new TextInputEditText(searchBox.getContext());
        query.setSingleLine(true);
        query.setText(memoryQuery);
        query.setImeOptions(android.view.inputmethod.EditorInfo.IME_ACTION_SEARCH);
        query.setOnEditorActionListener((view, action, event) -> {
            memoryQuery = query.getText() == null ? "" : query.getText().toString().trim();
            loadMemoryData(memoryQuery);
            return true;
        });
        searchBox.addView(query);
        panel.addView(searchBox);
        MaterialButton search = button("搜索记忆", false);
        search.setOnClickListener(v -> {
            memoryQuery = query.getText() == null ? "" : query.getText().toString().trim();
            loadMemoryData(memoryQuery);
        });
        panel.addView(search);
        TextView result = paragraph("正在读取记忆…");
        result.setTag("memory_results");
        result.setPadding(0, dp(8), 0, 0);
        panel.addView(result);
    }

    private void loadMemoryData(String query) {
        if (!memoryExpanded || api == null || !api.hasSession()) return;
        String encoded = UriEncode.query(query == null ? "" : query);
        perform(() -> {
            JSONObject result = new JSONObject();
            result.put("active", api.get("/v1/memories?status=active&limit=30&query=" + encoded));
            result.put("proposed", api.get("/v1/memories?status=proposed&limit=30&query=" + encoded));
            result.put("candidates", api.get("/v1/memories/consolidation-candidates?limit=30"));
            return result;
        }, this::renderMemories);
    }

    private void renderMemories(JSONObject data) {
        if (screen != Screen.DASHBOARD || dashboardScroll == null) return;
        LinearLayout column = findMemoryContainer();
        if (column == null) return;
        column.removeAllViews();
        TextInputLayout searchBox = inputBox("搜索记忆关键词");
        TextInputEditText query = new TextInputEditText(searchBox.getContext());
        query.setSingleLine(true);
        query.setText(memoryQuery);
        searchBox.addView(query);
        column.addView(searchBox);
        MaterialButton search = button("搜索记忆", false);
        search.setOnClickListener(v -> {
            memoryQuery = query.getText() == null ? "" : query.getText().toString().trim();
            loadMemoryData(memoryQuery);
        });
        column.addView(search);

        JSONArray proposed = data.optJSONObject("proposed").optJSONArray("memories");
        JSONArray active = data.optJSONObject("active").optJSONArray("memories");
        addSubheading(column, "待确认 " + safeLength(proposed));
        if (proposed == null || proposed.length() == 0) column.addView(paragraph("没有待确认的记忆。"));
        else for (int i = 0; i < proposed.length(); i++) {
            JSONObject item = proposed.optJSONObject(i);
            if (item != null) column.addView(memoryItem(item, true));
        }
        addSubheading(column, "已确认 " + safeLength(active));
        if (active == null || active.length() == 0) column.addView(paragraph("没有匹配的已确认记忆。"));
        else for (int i = 0; i < active.length(); i++) {
            JSONObject item = active.optJSONObject(i);
            if (item != null) column.addView(memoryItem(item, false));
        }
        JSONArray candidates = data.optJSONObject("candidates").optJSONArray("candidates");
        addSubheading(column, "待人工判断的归并候选 " + safeLength(candidates));
        if (candidates == null || candidates.length() == 0) column.addView(paragraph("暂无归并候选。"));
        else for (int i = 0; i < candidates.length(); i++) {
            JSONObject candidate = candidates.optJSONObject(i);
            if (candidate != null) column.addView(mergeCandidate(candidate));
        }
    }

    private LinearLayout findMemoryContainer() {
        if (dashboardScroll == null) return null;
        return findTaggedLinear((ViewGroup) dashboardScroll.getChildAt(0), "memory_panel");
    }

    private LinearLayout findTaggedLinear(ViewGroup parent, String tag) {
        if (parent == null) return null;
        for (int i = 0; i < parent.getChildCount(); i++) {
            View child = parent.getChildAt(i);
            if (tag.equals(child.getTag()) && child instanceof LinearLayout) return (LinearLayout) child;
            if (child instanceof ViewGroup) {
                LinearLayout found = findTaggedLinear((ViewGroup) child, tag);
                if (found != null) return found;
            }
        }
        return null;
    }

    private View memoryItem(JSONObject memory, boolean proposed) {
        MaterialCardView card = card();
        card.setCardBackgroundColor(SURFACE_CONTAINER);
        LinearLayout column = cardColumn(card);
        String title = memory.optString("subject", "未命名记忆");
        column.addView(label(title));
        TextView summary = paragraph(memorySummary(memory));
        summary.setPadding(0, dp(4), 0, dp(4));
        column.addView(summary);
        column.addView(paragraph(memory.optString("type", "memory") + " · 来源 " + memory.optInt("evidence_count", 0) + " 条 · 重要度 " + Math.round(memory.optDouble("importance", 0) * 100) + "%"));
        String id = memory.optString("id", "");
        int revision = memory.optInt("revision", 1);
        LinearLayout actions = new LinearLayout(this);
        actions.setGravity(Gravity.CENTER_VERTICAL);
        if (proposed) {
            MaterialButton accept = compactButton("确认", true);
            accept.setOnClickListener(v -> reviewMemory(id, revision, "confirm"));
            actions.addView(accept, weightedParams(1, dp(44), dp(3)));
            MaterialButton reject = compactButton("拒绝", false);
            reject.setOnClickListener(v -> reviewMemory(id, revision, "reject"));
            actions.addView(reject, weightedParams(1, dp(44), dp(3)));
        } else {
            MaterialButton correct = compactButton("更正", false);
            correct.setOnClickListener(v -> correctMemory(memory));
            actions.addView(correct, weightedParams(1, dp(44), dp(3)));
        }
        MaterialButton delete = compactButton("删除", false);
        delete.setOnClickListener(v -> chooseMemoryDeleteScope(id));
        actions.addView(delete, weightedParams(1, dp(44), dp(3)));
        column.addView(actions);
        return card;
    }

    private View mergeCandidate(JSONObject item) {
        JSONObject primary = item.optJSONObject("primary");
        JSONObject duplicate = item.optJSONObject("candidate");
        if (primary == null || duplicate == null) return paragraph("归并候选数据无效，刷新后重试。");
        MaterialCardView card = card();
        card.setCardBackgroundColor(SURFACE_CONTAINER);
        LinearLayout column = cardColumn(card);
        column.addView(label(primary.optString("subject", "候选")));
        column.addView(paragraph("记忆 A：" + memorySummary(primary)));
        column.addView(paragraph("记忆 B：" + memorySummary(duplicate)));
        column.addView(paragraph(item.optString("review_reason", "请人工确认两条记忆是否表达同一含义。")));
        MaterialButton merge = compactButton("确认同义并归并", false);
        merge.setOnClickListener(v -> confirmMerge(primary, duplicate));
        column.addView(merge);
        return card;
    }

    private void reviewMemory(String id, int revision, String action) {
        new MaterialAlertDialogBuilder(this)
                .setTitle(action.equals("confirm") ? "确认这条记忆？" : "拒绝这条记忆？")
                .setMessage(action.equals("confirm") ? "确认后，这条记忆会进入后续可检索的个人记忆。" : "拒绝后，这条候选不会作为已确认记忆使用。")
                .setNegativeButton("取消", null)
                .setPositiveButton(action.equals("confirm") ? "确认记忆" : "拒绝记忆", (d, w) -> {
                    JSONObject body = new JSONObject();
                    try { body.put("revision", revision); body.put("action", action); }
                    catch (JSONException exception) { showError(exception.getMessage()); return; }
                    perform(() -> api.patch("/v1/memories/" + UriEncode.pathSegment(id), body), response -> loadMemoryData(memoryQuery));
                }).show();
    }

    private void correctMemory(JSONObject memory) {
        EditText editor = new EditText(this);
        editor.setText(memory.optJSONObject("object") == null ? "{}" : memory.optJSONObject("object").toString());
        editor.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        editor.setMinLines(4);
        editor.setGravity(Gravity.TOP | Gravity.START);
        AlertDialog dialog = new MaterialAlertDialogBuilder(this)
                .setTitle("更正记忆内容")
                .setMessage("编辑这条记忆的结构化内容；保存后会形成新版本。")
                .setView(editor)
                .setNegativeButton("取消", null)
                .setPositiveButton("保存更正", null)
                .create();
        dialog.setOnShowListener(ignored -> dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            try {
                JSONObject object = new JSONObject(editor.getText().toString());
                if (object.length() == 0) throw new JSONException("至少保留一个 JSON 字段");
                JSONObject body = new JSONObject();
                body.put("revision", memory.optInt("revision", 1));
                body.put("action", "correct");
                body.put("object", object);
                dialog.dismiss();
                perform(() -> api.patch("/v1/memories/" + UriEncode.pathSegment(memory.optString("id")), body), response -> loadMemoryData(memoryQuery));
            } catch (JSONException exception) {
                editor.setError("请输入有效的非空 JSON 对象");
            }
        }));
        dialog.show();
    }

    private void chooseMemoryDeleteScope(String memoryId) {
        String[] choices = {"只删除这条记忆", "同时删除相关来源记录"};
        new MaterialAlertDialogBuilder(this)
                .setTitle("选择删除范围")
                .setItems(choices, (dialog, which) -> previewMemoryDeletion(memoryId, which == 1))
                .setNegativeButton("取消", null)
                .show();
    }

    private void previewMemoryDeletion(String memoryId, boolean includeSources) {
        JSONObject body = new JSONObject();
        try { body.put("object_type", "memory"); body.put("object_id", memoryId); body.put("include_sources", includeSources); }
        catch (JSONException exception) { showError(exception.getMessage()); return; }
        perform(() -> api.post("/v1/deletions/preview", body, null), preview -> {
            JSONObject counts = preview.optJSONObject("counts");
            String description = "将删除 " + counts.optInt("memories") + " 条记忆、" + counts.optInt("source_events") + " 条来源事件、" + counts.optInt("messages") + " 条消息及 " + counts.optInt("world_events") + " 条世界事件。\n\n此操作不可撤销。";
            new MaterialAlertDialogBuilder(this)
                    .setTitle("确认删除范围")
                    .setMessage(description)
                    .setNegativeButton("保留数据", null)
                    .setPositiveButton("确认删除", (dialog, which) -> {
                        JSONObject confirm = new JSONObject();
                        try { confirm.put("preview_token", preview.getString("preview_token")); }
                        catch (JSONException exception) { showError(exception.getMessage()); return; }
                        Map<String, String> headers = new HashMap<>();
                        headers.put("Idempotency-Key", UUID.randomUUID().toString());
                        perform(() -> api.post("/v1/deletions/confirm", confirm, headers), result -> {
                            showToast("记忆已删除");
                            loadMemoryData(memoryQuery);
                        });
                    }).show();
        });
    }

    private void confirmMerge(JSONObject primary, JSONObject duplicate) {
        new MaterialAlertDialogBuilder(this)
                .setTitle("确认归并这两条记忆？")
                .setMessage("请确认它们确实表达同一个意思。归并会保留双方证据，并把第二条标记为已吸收。\n\nA：" + memorySummary(primary) + "\n\nB：" + memorySummary(duplicate))
                .setNegativeButton("暂不归并", null)
                .setPositiveButton("确认同义并归并", (dialog, which) -> {
                    JSONObject body = new JSONObject();
                    try {
                        body.put("primary_revision", primary.optInt("revision", 1));
                        body.put("duplicate_memory_id", duplicate.optString("id"));
                        body.put("duplicate_revision", duplicate.optInt("revision", 1));
                        body.put("confirm_same_meaning", true);
                    } catch (JSONException exception) { showError(exception.getMessage()); return; }
                    Map<String, String> headers = new HashMap<>();
                    headers.put("Idempotency-Key", UUID.randomUUID().toString());
                    perform(() -> api.post("/v1/memories/" + UriEncode.pathSegment(primary.optString("id")) + "/merge", body, headers), result -> loadMemoryData(memoryQuery));
                }).show();
    }

    private void addServerSwitch(LinearLayout parent, String key, String title, String detail, boolean checked, boolean enabled, boolean sensitive) {
        SwitchMaterial row = permissionSwitch(title, detail, checked, enabled);
        serverSwitches.put(key, row);
        row.setOnCheckedChangeListener((button, isChecked) -> {
            serverDirty = true;
            permissionDirty = true;
            updateSaveButton();
        });
        parent.addView(row);
    }

    private void addProfileSwitch(LinearLayout parent, String key, String title, String detail, boolean checked, boolean enabled) {
        SwitchMaterial row = permissionSwitch(title, detail, checked, enabled);
        profileSwitches.put(key, row);
        row.setOnCheckedChangeListener((button, isChecked) -> {
            profileDirty = true;
            permissionDirty = true;
            updateSaveButton();
        });
        parent.addView(row);
    }

    private void addCategorySwitch(LinearLayout parent, boolean personal, String id, String title, boolean checked, boolean enabled) {
        SwitchMaterial row = permissionSwitch(title, "", checked, enabled);
        Map<String, SwitchMaterial> target = personal ? profileSwitches : serverSwitches;
        target.put("category:" + id, row);
        row.setOnCheckedChangeListener((button, isChecked) -> {
            Set<String> set = personal ? profileDraftCategories : serverDraftCategories;
            if (isChecked) set.add(id); else set.remove(id);
            if (personal) profileDirty = true; else serverDirty = true;
            permissionDirty = true;
            updateSaveButton();
        });
        parent.addView(row);
    }

    private SwitchMaterial permissionSwitch(String title, String detail, boolean checked, boolean enabled) {
        SwitchMaterial row = new SwitchMaterial(this);
        if (detail != null && !detail.isEmpty()) {
            SpannableString lines = new SpannableString(title + "\n" + detail);
            lines.setSpan(new RelativeSizeSpan(0.78f), title.length() + 1, lines.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
            lines.setSpan(new ForegroundColorSpan(MUTED), title.length() + 1, lines.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
            row.setText(lines);
        } else row.setText(title);
        if (detail != null && !detail.isEmpty()) row.setContentDescription(title + "。" + detail);
        row.setTextColor(TEXT);
        row.setTextSize(15);
        row.setPadding(dp(6), dp(8), dp(4), dp(8));
        row.setMinHeight(dp(detail == null || detail.isEmpty() ? 48 : 68));
        row.setChecked(checked);
        row.setEnabled(enabled);
        switchAvailability.put(row, enabled);
        return row;
    }

    private void resetPermissionDrafts() {
        serverDirty = false;
        profileDirty = false;
        permissionDirty = false;
        weeklyDigestDirty = false;
        if (weeklySaveBar != null) weeklySaveBar.setVisibility(View.GONE);
        serverDraftCategories.clear();
        profileDraftCategories.clear();
    }

    private boolean hasUnsavedChanges() {
        return permissionDirty || weeklyDigestDirty;
    }

    private void updateSaveButton() {
        if (savePermissionsButton != null) {
            savePermissionsButton.setVisibility(permissionDirty ? View.VISIBLE : View.GONE);
            savePermissionsButton.setEnabled(!busy);
        }
    }

    private void confirmPermissionSave() {
        if (!permissionDirty) return;
        JSONObject server = serverPolicySnapshot.optJSONObject("policy");
        JSONObject personal = profileSnapshot.optJSONObject("profile");
        boolean enabling = isEnabling(server, "full_context_access_enabled", serverSwitches)
                || isEnabling(server, "autonomy_enabled", serverSwitches)
                || isEnabling(server, "learning_enabled", serverSwitches)
                || isEnabling(server, "web_read_enabled", serverSwitches)
                || isEnabling(server, "web_search_enabled", serverSwitches)
                || isEnabling(server, "wechat_enabled", serverSwitches)
                || isEnabling(server, "wechat_proactive_enabled", serverSwitches)
                || isEnabling(personal, "autonomy_enabled", profileSwitches)
                || isEnabling(personal, "wechat_proactive_enabled", profileSwitches)
                || isAddingCategory(server.optJSONArray("allowed_categories"), serverDraftCategories)
                || isAddingCategory(personal.optJSONArray("allowed_categories"), profileDraftCategories);
        String note = enabling
                ? "你正在开启一项或多项能力/行为类别。联网读取会访问公开网页；学习和自主行动会消耗已配置的模型预算；微信主动发送会向你的个人微信发消息。请核对开关与服务端预算后继续。"
                : "将保存当前权限开关。关闭权限后，待执行的相关主动消息可能会被撤销。";
        new MaterialAlertDialogBuilder(this)
                .setTitle("保存权限变更")
                .setMessage(note)
                .setNegativeButton("继续检查", null)
                .setPositiveButton("保存", (dialog, which) -> savePermissions())
                .show();
    }

    private boolean isEnabling(JSONObject original, String key, Map<String, SwitchMaterial> switches) {
        SwitchMaterial sw = switches.get(key);
        return original != null && sw != null && !original.optBoolean(key) && sw.isChecked();
    }

    private boolean isAddingCategory(JSONArray original, Set<String> draft) {
        for (String id : draft) if (!contains(original, id)) return true;
        return false;
    }

    private void savePermissions() {
        final boolean saveServer = serverDirty;
        final boolean saveProfile = profileDirty;
        final boolean[] serverSaved = {false};
        final Map<String, Boolean> serverValues = collectSwitchValues(serverSwitches);
        final Map<String, Boolean> profileValues = collectSwitchValues(profileSwitches);
        final Set<String> serverCategories = new HashSet<>(serverDraftCategories);
        final Set<String> profileCategories = new HashSet<>(profileDraftCategories);
        final int[] cancelled = {0};
        perform(() -> {
            if (saveServer) {
                JSONObject body = new JSONObject();
                JSONObject policy = new JSONObject(serverPolicySnapshot.getJSONObject("policy").toString());
                for (String key : new String[]{"full_context_access_enabled", "autonomy_enabled", "learning_enabled", "web_read_enabled", "web_search_enabled", "wechat_enabled", "wechat_proactive_enabled"}) {
                    if (serverValues.containsKey(key)) policy.put(key, serverValues.get(key));
                }
                policy.put("allowed_categories", categoryArray(serverCategories));
                body.put("revision", serverPolicySnapshot.optInt("revision"));
                body.put("policy", policy);
                JSONObject updated = api.put("/v1/admin/server-policy", body);
                cancelled[0] += updated.optInt("cancelled_pending_count", 0);
                serverSaved[0] = true;
            }
            if (saveProfile) {
                JSONObject latest = saveServer ? api.get("/v1/admin/autonomy-profile") : profileSnapshot;
                JSONObject profile = new JSONObject(latest.getJSONObject("profile").toString());
                for (String key : new String[]{"autonomy_enabled", "wechat_proactive_enabled"}) {
                    if (profileValues.containsKey(key)) profile.put(key, profileValues.get(key));
                }
                Set<String> effectiveProfileCategories = new HashSet<>(profileCategories);
                effectiveProfileCategories.retainAll(serverCategories);
                profile.put("allowed_categories", categoryArray(effectiveProfileCategories));
                JSONObject body = new JSONObject();
                body.put("revision", latest.optInt("revision"));
                body.put("ceiling_fingerprint", latest.optString("ceiling_fingerprint"));
                body.put("profile", profile);
                JSONObject updated = api.put("/v1/admin/autonomy-profile", body);
                cancelled[0] += updated.optInt("cancelled_pending_count", 0);
            }
            JSONObject response = new JSONObject();
            response.put("cancelled_pending_count", cancelled[0]);
            return response;
        }, result -> {
            int cancelledCount = result.optInt("cancelled_pending_count", 0);
            showToast(cancelledCount > 0 ? "权限已保存，并撤销 " + cancelledCount + " 条待发消息" : "权限已保存");
            loadDashboard();
        }, exception -> {
            String detail = exception.getMessage();
            if (serverSaved[0]) detail = "服务器权限上限已保存，但个人授权未完成。请刷新核对后重试。";
            showError(detail);
            loadDashboard();
        });
    }

    private void logout() {
        if (hasUnsavedChanges()) {
            new MaterialAlertDialogBuilder(this)
                    .setTitle("还有未保存的设置")
                    .setMessage("退出前是否放弃当前权限或周报设置？")
                    .setNegativeButton("继续编辑", null)
                    .setPositiveButton("放弃并退出", (dialog, which) -> {
                        resetPermissionDrafts();
                        logout();
                    }).show();
            return;
        }
        if (!api.hasSession()) { showLogin(null); return; }
        new MaterialAlertDialogBuilder(this)
                .setTitle("退出控制中心？")
                .setMessage("退出后需要重新输入管理员密码。")
                .setNegativeButton("留在这里", null)
                .setPositiveButton("退出登录", (dialog, which) -> perform(() -> api.post("/v1/auth/logout", new JSONObject(), null), result -> {
                    api.clearSession();
                    overviewSnapshot = null;
                    serverPolicySnapshot = null;
                    profileSnapshot = null;
                    weeklyDigestSnapshot = null;
                    showLogin(null);
                }, exception -> {
                    api.clearSession();
                    showLogin("已清除此手机会话。服务器状态：" + exception.getMessage());
                })).show();
    }

    private <T> void perform(Callable<T> task, Consumer<T> success) { perform(task, success, this::handleFailure); }

    private <T> void perform(Callable<T> task, Consumer<T> success, Consumer<Exception> failure) {
        if (busy) return;
        busy = true;
        setBusy(true);
        io.execute(() -> {
            try {
                T value = task.call();
                runOnUiThread(() -> {
                    busy = false;
                    setBusy(false);
                    success.accept(value);
                });
            } catch (Exception exception) {
                runOnUiThread(() -> {
                    busy = false;
                    setBusy(false);
                    failure.accept(exception);
                });
            }
        });
    }

    private void setBusy(boolean value) {
        if (progress != null) progress.setVisibility(value ? View.VISIBLE : View.GONE);
        if (savePermissionsButton != null) savePermissionsButton.setEnabled(!value);
        if (saveWeeklyDigestButton != null) saveWeeklyDigestButton.setEnabled(!value);
        for (Map.Entry<SwitchMaterial, Boolean> entry : switchAvailability.entrySet()) {
            entry.getKey().setEnabled(value ? false : entry.getValue());
        }
        if (weeklyDigestTopicInput != null) weeklyDigestTopicInput.setEnabled(!value);
        if (weeklyDigestTimeInput != null) weeklyDigestTimeInput.setEnabled(!value);
        if (weeklyDigestWeekdayInput != null) weeklyDigestWeekdayInput.setEnabled(!value);
        if (!value) updateWeeklyAutoSendAvailability();
    }

    private void handleFailure(Exception exception) {
        if (exception instanceof AdminApiClient.ApiException && ((AdminApiClient.ApiException) exception).statusCode == 401) {
            api.clearSession();
            showLogin(exception.getMessage());
            return;
        }
        showError(exception.getMessage() == null ? "请求失败，请检查网络和服务状态。" : exception.getMessage());
    }

    private void showError(String message) {
        if (message == null || message.isEmpty()) message = "操作失败，请刷新后重试。";
        showToast(message);
    }

    private void showToast(String message) {
        Toast.makeText(this, message, Toast.LENGTH_LONG).show();
    }

    private void requestServerSwitch() {
        if (!hasUnsavedChanges()) { showConnectionForm(true); return; }
        new MaterialAlertDialogBuilder(this)
                .setTitle("还有未保存的设置")
                .setMessage("切换服务器会放弃尚未保存的权限或周报设置。")
                .setNegativeButton("继续编辑", null)
                .setPositiveButton("放弃并切换", (dialog, which) -> {
                    resetPermissionDrafts();
                    showConnectionForm(true);
                }).show();
    }

    @Override
    public void onBackPressed() {
        if (screen == Screen.DASHBOARD && memoryExpanded) {
            memoryExpanded = false;
            renderDashboard();
            return;
        }
        if (screen == Screen.DASHBOARD && hasUnsavedChanges()) {
            new MaterialAlertDialogBuilder(this)
                    .setTitle("设置尚未保存")
                    .setMessage("要放弃这次修改并退出控制中心吗？")
                    .setNegativeButton("返回编辑", null)
                    .setPositiveButton("放弃并退出", (dialog, which) -> {
                        resetPermissionDrafts();
                        finish();
                    }).show();
            return;
        }
        if (screen == Screen.CONNECT) {
            if (screenBeforeConnect == Screen.DASHBOARD && api.hasSession()) renderDashboard();
            else if (baseUri != null) finish();
            else super.onBackPressed();
            return;
        }
        if (screen == Screen.LOGIN) {
            if (baseUri != null) showConnectionForm(false);
            else super.onBackPressed();
            return;
        }
        super.onBackPressed();
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        if (isFinishing()) io.shutdownNow();
    }

    private LinearLayout pageColumn() {
        LinearLayout column = new LinearLayout(this);
        column.setOrientation(LinearLayout.VERTICAL);
        column.setPadding(dp(16), dp(16), dp(16), dp(12));
        return column;
    }

    private MaterialCardView card() {
        MaterialCardView card = new MaterialCardView(this);
        card.setRadius(dp(20));
        card.setCardElevation(dp(1));
        card.setStrokeWidth(dp(1));
        card.setStrokeColor(OUTLINE);
        card.setCardBackgroundColor(SURFACE);
        card.setUseCompatPadding(false);
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        params.bottomMargin = dp(10);
        card.setLayoutParams(params);
        return card;
    }

    private LinearLayout cardColumn(MaterialCardView card) {
        LinearLayout column = new LinearLayout(this);
        column.setOrientation(LinearLayout.VERTICAL);
        column.setPadding(dp(16), dp(14), dp(16), dp(14));
        card.addView(column, new MaterialCardView.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        return column;
    }

    private MaterialCardView sectionCard(String title, String subtitle) {
        MaterialCardView card = card();
        LinearLayout column = cardColumn(card);
        column.addView(label(title));
        if (subtitle != null && !subtitle.isEmpty()) {
            TextView description = paragraph(subtitle);
            description.setPadding(0, dp(4), 0, dp(8));
            column.addView(description);
        }
        return card;
    }

    private TextView heading(String text) {
        TextView view = label(text);
        view.setTextSize(25);
        view.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        view.setPadding(0, 0, 0, dp(6));
        return view;
    }

    private TextView label(String text) {
        TextView view = new TextView(this);
        view.setText(text);
        view.setTextColor(TEXT);
        view.setTextSize(16);
        view.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        return view;
    }

    private TextView paragraph(String text) {
        TextView view = new TextView(this);
        view.setText(text);
        view.setTextColor(MUTED);
        view.setTextSize(13);
        view.setLineSpacing(dp(2), 1.0f);
        return view;
    }

    private TextView addDetail(LinearLayout parent, String key, String value) {
        LinearLayout row = new LinearLayout(this);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setPadding(0, dp(5), 0, dp(5));
        TextView left = paragraph(key);
        TextView right = label(value);
        right.setTextSize(14);
        right.setGravity(Gravity.END);
        row.addView(left, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1));
        row.addView(right);
        parent.addView(row);
        return right;
    }

    private void addSubheading(LinearLayout parent, String text) {
        TextView heading = label(text);
        heading.setTextSize(14);
        heading.setTextColor(PRIMARY);
        heading.setPadding(0, dp(12), 0, dp(5));
        parent.addView(heading);
    }

    private TextInputLayout inputBox(String hint) {
        TextInputLayout box = new TextInputLayout(this);
        box.setHint(hint);
        box.setBoxBackgroundMode(TextInputLayout.BOX_BACKGROUND_OUTLINE);
        box.setBoxStrokeColor(OUTLINE);
        box.setHintTextColor(android.content.res.ColorStateList.valueOf(MUTED));
        box.setBoxCornerRadii(dp(14), dp(14), dp(14), dp(14));
        return box;
    }

    private MaterialButton button(String text, boolean primary) {
        MaterialButton button = new MaterialButton(this);
        button.setText(text);
        button.setTextColor(primary ? BG : TEXT);
        button.setBackgroundTintList(android.content.res.ColorStateList.valueOf(primary ? PRIMARY : SURFACE_CONTAINER));
        button.setCornerRadius(dp(14));
        button.setMinHeight(dp(50));
        button.setInsetTop(0);
        button.setInsetBottom(0);
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(50));
        params.topMargin = dp(8);
        button.setLayoutParams(params);
        return button;
    }

    private MaterialButton compactButton(String text, boolean primary) {
        MaterialButton button = button(text, primary);
        button.setMinHeight(dp(42));
        button.setTextSize(12);
        button.setCornerRadius(dp(12));
        button.setLayoutParams(new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(42)));
        return button;
    }

    private LinearLayout.LayoutParams weightedParams(float weight, int height, int horizontalMargin) {
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(0, height, weight);
        params.setMargins(horizontalMargin, dp(2), horizontalMargin, dp(2));
        return params;
    }

    private static boolean contains(JSONArray values, String target) {
        if (values == null) return false;
        for (int i = 0; i < values.length(); i++) if (target.equals(values.optString(i))) return true;
        return false;
    }

    private JSONObject findBudget(JSONArray budgets, String period) {
        if (budgets != null) for (int i = 0; i < budgets.length(); i++) {
            JSONObject item = budgets.optJSONObject(i);
            if (item != null && period.equals(item.optString("period_type"))) return item;
        }
        return new JSONObject();
    }

    private String modelLabel(JSONObject management) {
        if (management == null) return "模型状态未知";
        String provider = management.optString("model_provider", "mock");
        String model = management.optString("model_id", "mock-v1");
        return (provider.equals("deepseek") ? "DeepSeek" : "Mock") + " · " + model + " · 思考与回复仍在微信中进行";
    }

    private String statusLabel(String status) {
        return status.equals("ready") ? "在线" : "需要检查";
    }

    private String formatDuration(long seconds) {
        long days = seconds / 86_400;
        long hours = (seconds % 86_400) / 3_600;
        if (days > 0) return days + "天 " + hours + "小时";
        long minutes = (seconds % 3_600) / 60;
        if (hours > 0) return hours + "小时 " + minutes + "分";
        return minutes + "分钟";
    }

    private String money(long micro) { return String.format(Locale.CHINA, "¥%.2f", micro / 1_000_000.0); }

    private String displayTime(String value) {
        if (value == null || value.isEmpty() || value.equals("null")) return "尚无成功记录";
        return value.replace('T', ' ').replace("+00:00", " UTC").replace("Z", " UTC");
    }

    private int safeLength(JSONArray array) { return array == null ? 0 : array.length(); }

    private String memorySummary(JSONObject memory) {
        JSONObject object = memory.optJSONObject("object");
        StringBuilder text = new StringBuilder(memory.optString("predicate", ""));
        if (object != null) {
            Iterator<String> keys = object.keys();
            int count = 0;
            while (keys.hasNext() && count < 5) {
                String key = keys.next();
                String value = String.valueOf(object.opt(key));
                if (value.length() > 120) value = value.substring(0, 120) + "…";
                text.append(count == 0 ? " · " : "；").append(key).append("：").append(value);
                count++;
            }
        }
        if (text.length() > 360) return text.substring(0, 360) + "…";
        return text.toString();
    }

    private JSONArray categoryArray(Set<String> selected) {
        JSONArray values = new JSONArray();
        for (String id : CATEGORY_IDS) if (selected.contains(id)) values.put(id);
        return values;
    }

    private Map<String, Boolean> collectSwitchValues(Map<String, SwitchMaterial> switches) {
        Map<String, Boolean> values = new HashMap<>();
        for (Map.Entry<String, SwitchMaterial> entry : switches.entrySet()) {
            values.put(entry.getKey(), entry.getValue().isChecked());
        }
        return values;
    }

    private int dp(int value) { return (int) (value * getResources().getDisplayMetrics().density + 0.5f); }

    private static final class UriEncode {
        static String pathSegment(String value) {
        try { return URLEncoder.encode(value, StandardCharsets.UTF_8.name()).replace("+", "%20"); }
            catch (Exception ignored) { return ""; }
        }
        static String query(String value) {
            try { return URLEncoder.encode(value, StandardCharsets.UTF_8.name()); }
            catch (Exception ignored) { return ""; }
        }
    }
}
