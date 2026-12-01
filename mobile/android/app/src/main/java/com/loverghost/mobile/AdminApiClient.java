package com.loverghost.mobile;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URI;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Small same-origin client for the administrator endpoints used by the native control center. */
final class AdminApiClient {
    private static final int CONNECT_TIMEOUT_MS = 10_000;
    private static final int READ_TIMEOUT_MS = 15_000;

    private URI baseUri;
    private final Map<String, String> cookies = new LinkedHashMap<>();
    private String csrfToken;

    AdminApiClient(URI baseUri) {
        this.baseUri = baseUri;
    }

    void setBaseUri(URI value) {
        if (baseUri == null ? value != null : !baseUri.equals(value)) clearSession();
        baseUri = value;
    }

    URI getBaseUri() {
        return baseUri;
    }

    boolean hasSession() {
        return !cookies.isEmpty() && csrfToken != null && !csrfToken.isEmpty();
    }

    void clearSession() {
        cookies.clear();
        csrfToken = null;
    }

    JSONObject get(String path) throws IOException, JSONException {
        return request("GET", path, null, null, false);
    }

    JSONObject authenticate(JSONObject body) throws IOException, JSONException {
        return request("POST", "/v1/auth/login", body, null, false);
    }

    JSONObject post(String path, JSONObject body, Map<String, String> headers)
            throws IOException, JSONException {
        return request("POST", path, body, headers, true);
    }

    JSONObject patch(String path, JSONObject body) throws IOException, JSONException {
        return request("PATCH", path, body, null, true);
    }

    JSONObject put(String path, JSONObject body) throws IOException, JSONException {
        return request("PUT", path, body, null, true);
    }

    private JSONObject request(
            String method,
            String path,
            JSONObject body,
            Map<String, String> extraHeaders,
            boolean requireCsrf
    ) throws IOException, JSONException {
        URI target;
        try {
            target = baseUri.resolve(path);
        } catch (IllegalArgumentException exception) {
            throw new IOException("服务器地址无效，请重新连接。", exception);
        }
        if (!ServerAddress.sameOrigin(baseUri, target)) {
            throw new IOException("请求地址与已配置服务器不一致，已阻止请求。 ");
        }
        if (requireCsrf && (csrfToken == null || csrfToken.isEmpty())) {
            throw new ApiException(401, "登录已失效，请重新登录。", null);
        }

        HttpURLConnection connection = null;
        try {
            URL url = target.toURL();
            connection = (HttpURLConnection) url.openConnection();
            connection.setRequestMethod(method);
            connection.setConnectTimeout(CONNECT_TIMEOUT_MS);
            connection.setReadTimeout(READ_TIMEOUT_MS);
            connection.setInstanceFollowRedirects(false);
            connection.setUseCaches(false);
            connection.setRequestProperty("Accept", "application/json");
            connection.setRequestProperty("Connection", "close");
            if (!cookies.isEmpty()) connection.setRequestProperty("Cookie", cookieHeader());
            if (requireCsrf) connection.setRequestProperty("X-CSRF-Token", csrfToken);
            if (extraHeaders != null) {
                for (Map.Entry<String, String> entry : extraHeaders.entrySet()) {
                    connection.setRequestProperty(entry.getKey(), entry.getValue());
                }
            }
            if (body != null) {
                connection.setDoOutput(true);
                connection.setRequestProperty("Content-Type", "application/json; charset=utf-8");
                byte[] payload = body.toString().getBytes(StandardCharsets.UTF_8);
                try (OutputStream output = connection.getOutputStream()) {
                    output.write(payload);
                }
            }

            int status = connection.getResponseCode();
            rememberCookies(setCookieHeaders(connection));
            if (status >= 300 && status < 400) {
                throw new IOException("服务器返回了重定向；为保护管理员会话，App 不会跟随重定向。");
            }
            InputStream stream = status >= 400 ? connection.getErrorStream() : connection.getInputStream();
            String responseText = stream == null ? "" : readUtf8(stream);
            if (status == HttpURLConnection.HTTP_NO_CONTENT || responseText.isEmpty()) {
                if (status >= 400) throw apiError(status, responseText);
                return new JSONObject();
            }
            JSONObject response;
            try {
                response = new JSONObject(responseText);
            } catch (JSONException exception) {
                if (status >= 300 && status < 400) {
                    throw new IOException("服务器返回了重定向；为保护管理员会话，App 不会跟随重定向。");
                }
                throw new IOException("服务器返回的数据无法识别，请检查服务版本。", exception);
            }
            if (status >= 400) throw apiError(status, response);
            if (response.has("csrf_token")) csrfToken = response.optString("csrf_token", null);
            return response;
        } finally {
            if (connection != null) connection.disconnect();
        }
    }

    private List<String> setCookieHeaders(HttpURLConnection connection) {
        for (Map.Entry<String, List<String>> entry : connection.getHeaderFields().entrySet()) {
            if (entry.getKey() != null && entry.getKey().equalsIgnoreCase("Set-Cookie")) {
                return entry.getValue();
            }
        }
        return null;
    }

    private ApiException apiError(int status, String raw) {
        try {
            return apiError(status, new JSONObject(raw));
        } catch (JSONException ignored) {
            return new ApiException(status, genericError(status), null);
        }
    }

    private ApiException apiError(int status, JSONObject response) {
        String message = response.optJSONObject("error") == null
                ? genericError(status)
                : response.optJSONObject("error").optString("message", genericError(status));
        return new ApiException(status, message, response.optJSONObject("error") == null
                ? null
                : response.optJSONObject("error").optString("code", null));
    }

    private String genericError(int status) {
        if (status == 401) return "登录已失效，请重新登录。";
        if (status == 403) return "本次操作未通过权限校验，请重新登录后再试。";
        if (status == 409) return "服务器状态已变化，请刷新页面后重试。";
        return "请求失败（" + status + "），请检查服务状态后重试。";
    }

    private String cookieHeader() {
        StringBuilder value = new StringBuilder();
        for (Map.Entry<String, String> cookie : cookies.entrySet()) {
            if (value.length() > 0) value.append("; ");
            value.append(cookie.getKey()).append('=').append(cookie.getValue());
        }
        return value.toString();
    }

    private void rememberCookies(List<String> values) {
        if (values == null) return;
        for (String header : values) {
            if (header == null) continue;
            int separator = header.indexOf(';');
            String pair = separator >= 0 ? header.substring(0, separator) : header;
            int equals = pair.indexOf('=');
            if (equals <= 0) continue;
            String name = pair.substring(0, equals).trim();
            String value = pair.substring(equals + 1).trim();
            if (!name.isEmpty() && !value.isEmpty()) cookies.put(name, value);
        }
    }

    private String readUtf8(InputStream input) throws IOException {
        try (InputStream stream = input; ByteArrayOutputStream output = new ByteArrayOutputStream()) {
            byte[] buffer = new byte[4096];
            int read;
            while ((read = stream.read(buffer)) != -1) output.write(buffer, 0, read);
            return output.toString(StandardCharsets.UTF_8.name());
        }
    }

    static final class ApiException extends IOException {
        final int statusCode;
        final String errorCode;

        ApiException(int statusCode, String message, String errorCode) {
            super(message);
            this.statusCode = statusCode;
            this.errorCode = errorCode;
        }
    }
}
