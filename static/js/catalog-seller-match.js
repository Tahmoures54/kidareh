(() => {
  "use strict";
  const grid = document.getElementById("pageListings");
  if (!grid) return;
  const csrf = document.querySelector('meta[name="csrf-token"]')?.content || "";
  const call = async (url, options = {}) => {
    const response = await fetch(url, {
      credentials: "same-origin", ...options,
      headers: { Accept: "application/json", "X-CSRF-Token": csrf, ...(options.headers || {}) },
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.message || data.error || "عملیات ناموفق بود.");
    return data;
  };
  const attach = async (article) => {
    if (article.querySelector(".catalog-seller-match")) return;
    const link = article.querySelector('a[href^="/product/"]');
    const listingId = Number(link?.getAttribute("href")?.split("/").pop());
    if (!Number.isInteger(listingId) || listingId < 1) return;
    const box = document.createElement("details"); box.className = "catalog-seller-match";
    const summary = document.createElement("summary"); summary.textContent = "اتصال به کاتالوگ استاندارد";
    const body = document.createElement("div"); body.className = "catalog-seller-match-body";
    const input = document.createElement("input"); input.type = "search"; input.maxLength = 100; input.placeholder = "نام برند یا مدل استاندارد";
    const search = document.createElement("button"); search.type = "button"; search.className = "button button-outline"; search.textContent = "یافتن محصول";
    const select = document.createElement("select"); select.setAttribute("aria-label","انتخاب محصول استاندارد"); select.hidden = true;
    const submit = document.createElement("button"); submit.type = "button"; submit.className = "button button-primary"; submit.textContent = "ارسال برای بررسی"; submit.hidden = true;
    const status = document.createElement("p"); status.className = "muted-copy"; status.setAttribute("role","status");
    search.addEventListener("click", async () => {
      if (input.value.trim().length < 2) { status.textContent = "حداقل دو نویسه وارد کن."; return; }
      search.disabled = true; status.textContent = "در حال جست‌وجو…";
      try {
        const data = await call("/api/catalog/products?q=" + encodeURIComponent(input.value.trim()));
        select.replaceChildren();
        for (const product of data.items) {
          const option = document.createElement("option"); option.value = product.id;
          option.textContent = [product.canonical_name,product.brand,product.model,product.variant].filter(Boolean).join(" · ");
          select.append(option);
        }
        select.hidden = !data.items.length; submit.hidden = !data.items.length;
        status.textContent = data.items.length ? "محصول دقیق را انتخاب کن. اگر مدل یا ظرفیت متفاوت است، تطبیق را ارسال نکن." : "محصولی پیدا نشد؛ با مدیر پلتفرم برای افزودن محصول استاندارد هماهنگ کن.";
      } catch (error) { status.textContent = error.message; }
      finally { search.disabled = false; }
    });
    submit.addEventListener("click", async () => {
      if (!select.value) return;
      submit.disabled = true; status.textContent = "در حال ارسال…";
      try {
        await call("/api/catalog/listings/" + listingId + "/match", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ product_id: Number(select.value) }),
        });
        status.textContent = "برای بررسی مدیر ارسال شد؛ تا زمان تأیید در مقایسه عمومی نمایش داده نمی‌شود.";
        submit.hidden = true;
      } catch (error) { status.textContent = error.message; }
      finally { submit.disabled = false; }
    });
    body.append(input, search, select, submit, status); box.append(summary, body);
    article.querySelector(".page-listing-body")?.append(box);
    try {
      const data = await call("/api/catalog/listings/" + listingId + "/match");
      if (data.match) {
        summary.textContent = data.match.status === "approved" ? "محصول استاندارد تأیید شده: " + data.match.canonical_name :
          data.match.status === "pending" ? "تطبیق در انتظار بررسی مدیر" : "تطبیق قبلی رد شده؛ امکان ارسال دوباره وجود دارد";
      }
    } catch (_) { /* A non-owned or unavailable listing keeps the normal seller card unchanged. */ }
  };
  const scan = () => grid.querySelectorAll(".page-listing-card").forEach((article) => attach(article));
  new MutationObserver(scan).observe(grid, { childList: true, subtree: true });
  scan();
})();
