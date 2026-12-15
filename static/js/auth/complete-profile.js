(() => {
  "use strict";
  const form = document.querySelector("#completeProfileForm");
  if (!form || !window.KidarehAuth) return;
  const Auth = window.KidarehAuth;
  const feedback = document.querySelector("#completeProfileFeedback");
  const button = document.querySelector("#completeProfileButton");
  let busy = false;
  function selectedRole() { return form.querySelector('input[name="role"]:checked')?.value || ""; }
  const requestedNext = Auth.safeNext(new URLSearchParams(location.search).get("next") || "");
  const requestedPath = requestedNext.split(/[?#]/, 1)[0];
  if (requestedPath === "/seller" || requestedPath.startsWith("/seller/") || requestedPath === "/monetization") {
    const sellerChoice = form.querySelector('input[name="role"][value="seller"]');
    if (sellerChoice) sellerChoice.checked = true;
  }
  Auth.api("/api/auth/flow").then((state) => {
    if (state.state === "otp_pending") window.location.replace(Auth.nextUrl("/register/verify"));
    else if (state.state !== "profile_pending") window.location.replace("/register");
  }).catch(() => Auth.feedback(feedback, "وضعیت تأیید شماره دریافت نشد؛ صفحه را تازه‌سازی کنید.", true));
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy) return;
    const role = selectedRole();
    if (!role) { Auth.feedback(feedback, "لطفاً نوع حساب خود را انتخاب کنید: فروشگاه‌دار یا خریدار.", true); form.querySelector('input[name="role"]')?.focus(); return; }
    let marketCity = "";
    try { marketCity = localStorage.getItem("kidareh.marketCity") || ""; } catch (_) { /* City is optional when storage is unavailable. */ }
    const payload = { name: document.querySelector("#profileName").value.trim(), role, city: role === "buyer" ? marketCity : "" };
    if (!payload.name) { Auth.feedback(feedback, "نام و نام خانوادگی را وارد کنید.", true); return; }
    busy = true; button.disabled = true; button.textContent = "در حال ساخت حساب…";
    try {
      const data = await Auth.api("complete-profile", payload);
      const next = new URLSearchParams(location.search).get("next") || "";
      await Auth.redirectForUser(data.user, next);
    } catch (error) { Auth.feedback(feedback, error.message, true); }
    finally { busy = false; button.disabled = false; button.textContent = "ساخت حساب"; }
  });
})();
