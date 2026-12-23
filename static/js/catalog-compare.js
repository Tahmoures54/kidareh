(() => {
  "use strict";
  const root = document.getElementById("catalogComparePage");
  if (!root) return;
  const $ = (selector) => root.querySelector(selector);
  const state = { lat: null, lon: null, productId: null };
  const fmt = (value) => Number(value || 0).toLocaleString("fa-IR");
  const request = async (url) => {
    const response = await fetch(url, { headers: { Accept: "application/json" }, credentials: "same-origin" });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.message || data.error || "دریافت اطلاعات ناموفق بود.");
    return data;
  };
  const status = (selector, message) => { $(selector).textContent = message; };
  const renderProducts = (items) => {
    const target = $("#catalogProductResults");
    target.replaceChildren();
    for (const item of items) {
      const card = document.createElement("article");
      card.className = "catalog-product-card";
      const title = document.createElement("h3"); title.textContent = item.canonical_name;
      const meta = document.createElement("p");
      meta.textContent = [item.brand, item.model, item.variant].filter(Boolean).join(" · ") || item.category;
      const price = document.createElement("strong");
      price.textContent = item.min_price == null ? "هنوز پیشنهاد تأییدشده‌ای ندارد" :
        (item.min_price === item.max_price ? fmt(item.min_price) : fmt(item.min_price) + " تا " + fmt(item.max_price)) + " تومان";
      const count = document.createElement("small"); count.textContent = fmt(item.offer_count) + " پیشنهاد حضوری";
      const button = document.createElement("button"); button.type = "button"; button.className = "button button-primary";
      button.textContent = "مقایسه فروشگاه‌ها";
      button.addEventListener("click", () => loadOffers(item));
      card.append(title, meta, price, count, button); target.append(card);
    }
    $("#catalogProductsSection").hidden = false;
    $("#catalogProductCount").textContent = fmt(items.length) + " محصول";
  };
  const loadOffers = async (product) => {
    state.productId = product.id;
    $("#catalogOffersSection").hidden = false;
    $("#catalogSelectedProduct").textContent = product.canonical_name;
    status("#catalogOfferStatus", "در حال دریافت پیشنهادهای فروشندگان…");
    $("#catalogOfferResults").replaceChildren();
    const params = new URLSearchParams({ sort: $("#catalogOfferSort").value });
    const city = $("#catalogCity").value.trim();
    if (city) params.set("city", city);
    if (state.lat != null && state.lon != null) {
      params.set("lat", state.lat); params.set("lon", state.lon); params.set("radius_km", "25");
    }
    try {
      const data = await request("/api/catalog/products/" + product.id + "/offers?" + params.toString());
      const target = $("#catalogOfferResults");
      if (!data.items.length) {
        status("#catalogOfferStatus", "فعلاً پیشنهاد حضوری تأییدشده‌ای برای این محصول پیدا نشد.");
        return;
      }
      status("#catalogOfferStatus", fmt(data.count) + " پیشنهاد حضوری پیدا شد. قیمت و موجودی توسط فروشنده اعلام شده‌اند؛ پیش از مراجعه هماهنگ کن.");
      for (const item of data.items) {
        const card = document.createElement("article"); card.className = "catalog-offer-card";
        const heading = document.createElement("h3"); heading.textContent = item.store_name;
        const price = document.createElement("strong"); price.className = "catalog-offer-price"; price.textContent = fmt(item.price) + " تومان";
        const details = document.createElement("p");
        const priceFreshness = item.price_freshness.state === "fresh" ? "قیمت در ۲۴ ساعت اخیر به‌روزرسانی شده" :
          item.price_freshness.state === "recent" ? "قیمت در ۷ روز اخیر به‌روزرسانی شده" :
          item.price_freshness.state === "stale" ? "قیمت قدیمی؛ پیش از مراجعه تماس بگیر" : "زمان به‌روزرسانی قیمت نامشخص";
        const stockFreshness = item.stock_freshness.state === "fresh" ? "وضعیت موجودی در ۲۴ ساعت اخیر به‌روزرسانی شده" :
          item.stock_freshness.state === "recent" ? "وضعیت موجودی در ۷ روز اخیر به‌روزرسانی شده" :
          item.stock_freshness.state === "stale" ? "اطلاعات موجودی قدیمی؛ پیش از مراجعه تماس بگیر" : "زمان به‌روزرسانی موجودی نامشخص";
        details.textContent = [item.city, item.address, item.hours, item.distance_km == null ? "" : fmt(item.distance_km) + " کیلومتر", priceFreshness, stockFreshness].filter(Boolean).join(" · ");
        const stock = document.createElement("span"); stock.className = "catalog-stock";
        stock.textContent = item.seller_reports_in_stock ? (item.stock_quantity == null ? "فروشنده اعلام کرده موجود است" : "موجودی اعلام‌شده: " + fmt(item.stock_quantity)) : "برای اطلاع از موجودی تماس بگیرید";
        const link = document.createElement("a"); link.className = "button button-outline"; link.href = "/product/" + item.listing_id; link.textContent = "مشاهده کالا و ارتباط با فروشنده";
        card.append(heading, price, details, stock, link); target.append(card);
      }
    } catch (error) { status("#catalogOfferStatus", error.message); }
  };
  $("#catalogSearchForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    status("#catalogSearchStatus", "در حال جست‌وجوی کاتالوگ…");
    $("#catalogOffersSection").hidden = true;
    const params = new URLSearchParams({ q: $("#catalogQuery").value.trim(), limit: "30" });
    if ($("#catalogCity").value.trim()) params.set("city", $("#catalogCity").value.trim());
    try {
      const data = await request("/api/catalog/products?" + params.toString());
      renderProducts(data.items);
      status("#catalogSearchStatus", data.items.length ? "محصول استاندارد موردنظر را انتخاب کن." : "محصول استانداردی پیدا نشد؛ می‌توانی نام یا مدل را دقیق‌تر وارد کنی.");
    } catch (error) { status("#catalogSearchStatus", error.message); }
  });
  $("#catalogNearby").addEventListener("click", () => {
    if (!navigator.geolocation) { status("#catalogSearchStatus", "مرورگر امکان دریافت موقعیت را ندارد."); return; }
    status("#catalogSearchStatus", "در انتظار اجازه موقعیت مکانی…");
    navigator.geolocation.getCurrentPosition((position) => {
      state.lat = position.coords.latitude; state.lon = position.coords.longitude;
      status("#catalogSearchStatus", "موقعیت ثبت شد؛ حالا کالا را جست‌وجو کن.");
      if (state.productId) {
        const title = $("#catalogSelectedProduct").textContent;
        loadOffers({ id: state.productId, canonical_name: title });
      }
    }, () => status("#catalogSearchStatus", "دریافت موقعیت انجام نشد. می‌توانی نام شهر را وارد کنی."), { enableHighAccuracy: false, timeout: 10000, maximumAge: 300000 });
  });
  $("#catalogOfferSort").addEventListener("change", () => {
    if (!state.productId) return;
    loadOffers({ id: state.productId, canonical_name: $("#catalogSelectedProduct").textContent });
  });
})();
