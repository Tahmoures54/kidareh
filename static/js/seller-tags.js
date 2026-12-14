/**
 * Seller Console — Tags page.
 * Loaded only from /seller/tags.
 * Handles listing selector population, tag purchase, and owned listings.
 */
(() => {
  const status = document.querySelector("#tagBuyStatus");
  const bannerStatus = document.querySelector("#bannerBuyStatus");
  const bannerCapacity = document.querySelector("#bannerCapacity");
  const bannerButton = document.querySelector("#storeBannerBuyButton");
  const campaignSelect = document.querySelector("#bannerCampaignSelect");
  const listingBox = document.querySelector("#tagOwnedListings");
  const csrf = document.querySelector('meta[name="csrf-token"]')?.content || "";
  const labels = {
    listing_tag_sale: "حراج",
    listing_tag_special: "فروش ویژه",
    listing_tag_discount: "تخفیف‌دار",
  };
  let items = [];

  if (!status || !listingBox) return;

  const say = (message, kind) => {
    status.textContent = message;
    status.classList.remove("is-error", "is-success");
    if (kind) status.classList.add(kind);
  };
  const sayBanner = (message, kind) => {
    if (!bannerStatus) return;
    bannerStatus.textContent = message;
    bannerStatus.classList.remove("is-error", "is-success");
    if (kind) bannerStatus.classList.add(kind);
  };

  const fmt = (value) => Number(value || 0).toLocaleString("fa-IR");
  const safe = (value) =>
    String(value ?? "").replace(
      /[&<>"]/g,
      (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])
    );

  const renderListingsError = (message) => {
    listingBox.setAttribute("aria-busy", "false");
    listingBox.replaceChildren(document.createTextNode(message + " "));
    const button = document.createElement("button");
    button.type = "button";
    button.className = "retry-btn";
    button.textContent = "تلاش دوباره";
    button.addEventListener("click", load);
    listingBox.appendChild(button);
  };

  async function load() {
    listingBox.setAttribute("aria-busy", "true");
    listingBox.textContent = "در حال بارگذاری…";
    try {
      const response = await fetch("/api/my/listings", {
        credentials: "same-origin",
        headers: { Accept: "application/json" },
      });
      if (response.status === 401) {
        listingBox.setAttribute("aria-busy", "false");
        listingBox.textContent =
          "برای خرید تگ و دیدن کالاهای خود، ابتدا وارد حساب فروشنده شوید.";
        return;
      }
      const data = await response.json();
      if (!response.ok) throw new Error(data.message || "بارگذاری کالاها ممکن نشد.");
      items = data.items || [];
      const credits = data.tag_credits || {};
      const creditSummary = '<div class="tag-credit-summary"><strong>موجودی اعتبارها</strong><span>تخفیف‌دار: ' +
        fmt(credits.listing_tag_discount) + '</span><span>حراج: ' + fmt(credits.listing_tag_sale) +
        '</span><span>فروش ویژه: ' + fmt(credits.listing_tag_special) + '</span></div>';
      listingBox.innerHTML = creditSummary + (items.length
        ? items.map((item) => {
            const active = item.active_tag
              ? '<span class="tag-active">تگ فعال: ' + safe(labels[item.active_tag] || "ویژه") +
                " · تا " + new Date(item.tag_ends_at).toLocaleDateString("fa-IR") + "</span>"
              : '<label class="tag-select">نوع برچسب <select class="tag-apply-type" aria-label="نوع برچسب برای ' +
                safe(item.title) + '"><option value="listing_tag_discount">تخفیف‌دار (' +
                fmt(credits.listing_tag_discount) + ')</option><option value="listing_tag_sale">حراج (' +
                fmt(credits.listing_tag_sale) + ')</option><option value="listing_tag_special">فروش ویژه (' +
                fmt(credits.listing_tag_special) + ')</option></select></label>' +
                '<button type="button" class="button button-outline tag-apply-button" data-listing="' +
                item.id + '">اعمال برچسب</button>';
            return '<div class="tag-owned-item"><div><strong>' + safe(item.title) +
              '</strong><small>' + safe(item.city) + ' · ' + fmt(item.price) +
              ' تومان</small></div><div class="tag-owned-actions">' + active + '</div></div>';
          }).join("")
        : '<div class="empty-page-state">هنوز کالایی ثبت نکرده‌ای. <a href="/seller#addProductPanel">اولین کالا را رایگان ثبت کن ←</a></div>');
      listingBox.setAttribute("aria-busy", "false");
    } catch (error) {
      renderListingsError(error.message || "بارگذاری کالاها ممکن نشد.");
    }
  }

  // ----- Buy buttons -----
  document.querySelectorAll(".tag-product-card .tag-buy-button").forEach((button) =>
    button.addEventListener("click", async () => {
      const card = button.closest(".tag-product-card");
      const quantity = Number(card.querySelector(".tag-quantity-input")?.value || 1);
      if (!Number.isInteger(quantity) || quantity < 1 || quantity > 500) {
        say("تعداد اعتبار باید بین ۱ تا ۵۰۰ باشد.", "is-error");
        return;
      }
      button.disabled = true;
      say("در حال آماده‌سازی پرداخت امن زیبال…");
      try {
        const response = await fetch("/api/monetization/orders", {
          method: "POST",
          credentials: "same-origin",
          headers: {
            "Content-Type": "application/json",
            "X-CSRF-Token": csrf,
            Accept: "application/json",
          },
          body: JSON.stringify({
            package_id: button.dataset.package,
            quantity,
          }),
        });
        const data = await response.json();
        if (!response.ok)
          throw new Error(
            data.message ||
              (data.error === "authentication_required"
                ? "ابتدا وارد حساب فروشنده شوید."
                : "شروع پرداخت ممکن نشد.")
          );
        if (!data.redirect_url) throw new Error("نشانی درگاه دریافت نشد.");
        window.location.assign(data.redirect_url);
      } catch (error) {
        say(error.message || "ارتباط با درگاه برقرار نشد.", "is-error");
        button.disabled = false;
      }
    })
  );

  // ----- Apply a purchased tag credit to a seller-owned listing -----
  listingBox.addEventListener("click", async (event) => {
    const button = event.target.closest(".tag-apply-button");
    if (!button) return;
    const row = button.closest(".tag-owned-item");
    const packageId = row.querySelector(".tag-apply-type").value;
    button.disabled = true;
    try {
      const response = await fetch("/api/listing-tags/apply", {
        method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf, Accept: "application/json" },
        body: JSON.stringify({ listing_id: Number(button.dataset.listing), package_id: packageId }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.message || "اعمال برچسب انجام نشد.");
      say(data.message || "برچسب فعال شد.", "is-success");
      await load();
    } catch (error) {
      say(error.message || "اعمال برچسب انجام نشد.", "is-error");
      button.disabled = false;
    }
  });

  // ----- Banner purchase and live capacity -----
  async function loadBannerPromotions() {
    const target = document.querySelector("#storeBannerOwned");
    if (!target) return;
    target.setAttribute("aria-busy", "true");
    try {
      const response = await fetch("/api/monetization/status", {
        credentials: "same-origin",
        headers: { Accept: "application/json" },
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.message || "وضعیت بنرها دریافت نشد.");
      const banners = (data.promotions || []).filter((item) => item.package_id === "store_banner_24h");
      const queue = data.banner_queue || [];
      const activeHtml = banners.map((item) =>
        '<div class="tag-owned-item"><div><strong>' + safe(item.campaign_label || "بنر کی‌داره") +
        '</strong><small>جایگاه ' + fmt(item.banner_slot_no) + ' · پایان نمایش: ' +
        new Date(item.ends_at).toLocaleString("fa-IR") +
        '</small></div><span class="tag-active">فعال</span></div>').join("");
      const queueHtml = queue.map((item, index) =>
        '<div class="tag-owned-item"><div><strong>' + safe(item.campaign_label || "سفارش بنر") +
        '</strong><small>نوبت ' + fmt(item.queue_position || index + 1) + ' · در صف انتظار</small></div><span class="tag-active">پرداخت‌شده</span></div>').join("");
      target.innerHTML = activeHtml + queueHtml ||
        '<div class="empty-page-state">در حال حاضر بنر فعال یا سفارش در صف انتظار نداری.</div>';
      target.setAttribute("aria-busy", "false");
    } catch (error) {
      target.textContent = error.message || "وضعیت بنرها در دسترس نیست.";
      target.setAttribute("aria-busy", "false");
    }
  }

  async function refreshBannerCapacity() {
    if (!bannerCapacity || !bannerButton) return;
    try {
      const response = await fetch("/api/monetization/packages", {
        credentials: "same-origin",
        headers: { Accept: "application/json" },
      });
      const data = await response.json();
      if (!response.ok) throw new Error("ظرفیت بنرها دریافت نشد.");
      const capacity = data.banner_capacity || { limit: 10, occupied: 0, available: 10 };
      bannerCapacity.textContent = capacity.available > 0
        ? `ظرفیت باقی‌مانده: ${fmt(capacity.available)} از ${fmt(capacity.limit)} جایگاه`
        : `ظرفیت تکمیل است؛ پس از پرداخت وارد صف می‌شوی. زمان تخمینی شروع: ${capacity.estimated_start_at ? new Date(capacity.estimated_start_at).toLocaleString("fa-IR") : "در حال محاسبه"}`;
      bannerCapacity.classList.toggle("is-full", capacity.available <= 0);
      bannerButton.disabled = !data.payment_enabled;
      if (!data.payment_enabled) {
        bannerCapacity.textContent = "درگاه پرداخت موقتاً در دسترس نیست.";
      }
    } catch (error) {
      bannerCapacity.textContent = error.message || "بررسی ظرفیت ممکن نشد.";
      bannerButton.disabled = true;
    }
  }

  if (bannerButton) {
    bannerButton.addEventListener("click", async () => {
      bannerButton.disabled = true;
      sayBanner("در حال آماده‌سازی پرداخت؛ ظرفیت و نوبت صف پیش از پرداخت نمایش داده شده است…");
      try {
        const response = await fetch("/api/monetization/orders", {
          method: "POST",
          credentials: "same-origin",
          headers: {
            "Content-Type": "application/json",
            "X-CSRF-Token": csrf,
            Accept: "application/json",
          },
          body: JSON.stringify({
            package_id: bannerButton.dataset.package,
            campaign_key: campaignSelect?.value || "always_on",
          }),
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.message || "خرید بنر شروع نشد.");
        if (!data.redirect_url) throw new Error("نشانی درگاه دریافت نشد.");
        window.location.assign(data.redirect_url);
      } catch (error) {
        sayBanner(error.message || "ارتباط با درگاه برقرار نشد.", "is-error");
        await refreshBannerCapacity();
      }
    });
  }

  // ----- URL feedback -----
  const params = new URLSearchParams(location.search);
  if (params.get("payment") === "success") {
    if (params.get("campaign") === "banner") {
      sayBanner("پرداخت تأیید شد؛ بنر فعال شد یا در صف انتظار قرار گرفت و پس از آزاد شدن جایگاه خودکار نمایش داده می‌شود.", "is-success");
    } else {
      say("پرداخت تأیید شد؛ اعتبار برچسب به موجودی شما اضافه شد. از بخش کالاهای من آن را اعمال کنید.", "is-success");
    }
  } else if (params.get("payment")) {
    const message = params.get("payment") === "queued"
      ? "پرداخت تأیید شد؛ سفارش شما با نوبت قطعی در صف انتظار ثبت شد و پس از آزاد شدن جایگاه خودکار فعال می‌شود."
      : "پرداخت تأیید نشد یا قابل بررسی نبود. اگر مبلغی کسر شده، اطلاعات سفارش را برای پیگیری نگه دارید.";
    say(message, "is-error");
    sayBanner(message, "is-error");
  }
  load();
  refreshBannerCapacity();
  loadBannerPromotions();
})();