
(function () {
    "use strict";

    const CMS = "https://studio.ducduong.id.vn";
    const KEY = "sl_authoring_auth_attempt_v3";

    let checking = false;
    let navigating = false;

    function showError(message) {
        if (document.getElementById("sl-auth-error")) return;

        const panel = document.createElement("div");
        panel.id = "sl-auth-error";
        panel.style.cssText =
            "padding:20px;margin:20px;" +
            "background:#fff3cd;border:1px solid #d6b656;" +
            "color:#333;border-radius:8px;";

        const text = document.createElement("p");
        text.textContent = message;
        panel.appendChild(text);

        const button = document.createElement("button");
        button.textContent = "Xac thuc lai Studio";

        button.onclick = function () {
            sessionStorage.removeItem(KEY);
            login();
        };

        panel.appendChild(button);
        document.body.prepend(panel);
    }

    function login() {
        if (navigating) return;

        navigating = true;
        sessionStorage.setItem(KEY, String(Date.now()));

        window.location.assign(
            CMS + "/smartlearning/authoring/login/" +
            "?return_to=" +
            encodeURIComponent(window.location.href)
        );
    }

    async function checkSession() {
        if (checking || navigating) return false;

        checking = true;

        try {
            const r = await fetch(
                CMS + "/smartlearning/authoring/session/",
                {
                    credentials: "include",
                    cache: "no-store",
                    redirect: "error"
                }
            );

            console.info("[SL Studio Session]", r.status);

            if (r.ok) {
                const data = await r.json();

                if (data.authenticated === true) {
                    sessionStorage.removeItem(KEY);
                    return true;
                }
            }

            if (r.status === 401) {
                const last = Number(
                    sessionStorage.getItem(KEY) || 0
                );

                if (Date.now() - last < 120000) {
                    showError(
                        "Khong the khoi tao phien Studio."
                    );
                } else {
                    login();
                }

                return false;
            }

            showError("Studio authentication HTTP " + r.status);

        } catch (error) {
            console.error("[SL Studio Session]", error);
            showError("Khong the ket noi Studio.");
        } finally {
            checking = false;
        }

        return false;
    }

    async function start() {
        console.info("[SL Authoring Auth V3] Started");

        if (!(await checkSession())) return;

        const scripts = document.querySelectorAll(
            "script[data-sl-authoring-src]"
        );

        for (const item of scripts) {
            await new Promise((resolve, reject) => {
                const script = document.createElement("script");

                script.src = item.dataset.slAuthoringSrc;
                script.async = false;
                script.onload = resolve;
                script.onerror = reject;

                document.head.appendChild(script);
            });
        }

        console.info("[SL Authoring Auth V3] Ready");

        window.addEventListener("focus", checkSession);

        document.addEventListener(
            "visibilitychange",
            function () {
                if (!document.hidden) checkSession();
            }
        );

        setInterval(function () {
            if (!document.hidden) checkSession();
        }, 30000);
    }

    function boot() {
        start().catch(function (error) {
            console.error("[SL Authoring]", error);
            showError("Khong the khoi chay Authoring.");
        });
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", boot);
    } else {
        boot();
    }
})();
