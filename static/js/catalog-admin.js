(() => {
  "use strict";
  const root = document.querySelector(".catalog-intelligence");
  const form = document.getElementById("catalogAdminProductForm");
  if (!root || !form) return;
  const csrf = document.querySelector('meta[name="csrf-token"]')?.content || "";
  const $ = (selector) => root.querySelector(selector);
  const call = async (url, options = {}) => {
    const response = await fetch(url, {
      credentials: "same-origin", ...options,
      headers: { Accept: "application/json", "X-CSRF-Token": csrf, ...(options.headers || {}) },
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.message || data.error || "عملیات ناموفق بود.");
    return data;
  };
  const setText = (selector, value) => { $(selector).textContent = value; };
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(form).entries());
    try {
      const data = await call("/api/catalog/products", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(values),
      });
      setText("#catalogAdminProductStatus", "محصول استاندارد با شناسه " + data.product_id + " ثبت شد.");
      form.reset();
    } catch (error) { setText("#catalogAdminProductStatus", error.message); }
  });
  const loadQueue = async () => {
    setText("#catalogAdminQueueStatus", "در حال دریافت تطبیق‌های در انتظار بررسی…");
    const target = $("#catalogAdminQueue"); target.replaceChildren();
    try {
      const data = await call("/api/admin/catalog/matches?limit=50");
      setText("#catalogAdminQueueStatus", data.count + " مورد در انتظار بررسی است.");
      for (const item of data.items) {
        const card = document.createElement("article"); card.className = "catalog-admin-item";
        const title = document.createElement("h3"); title.textContent = item.listing_title;
        const match = document.createElement("p"); match.textContent = "تطبیق پیشنهادی: " + item.canonical_name + " · " + [item.brand,item.model].filter(Boolean).join(" ");
        const meta = document.createElement("small"); meta.textContent = item.city + " · " + Number(item.price).toLocaleString("fa-IR") + " تومان";
        const note = document.createElement("input"); note.maxLength = 500; note.placeholder = "یادداشت بررسی (اختیاری)";
        const actions = document.createElement("div"); actions.className = "catalog-admin-actions";
        for (const status of ["approved","rejected"]) {
          const button = document.createElement("button"); button.type = "button"; button.className = status === "approved" ? "button button-primary" : "button button-outline";
          button.textContent = status === "approved" ? "تأیید تطبیق" : "رد تطبیق";
          button.addEventListener("click", async () => {
            button.disabled = true;
            try {
              await call("/api/admin/catalog/matches/" + item.id, {
                method: "PATCH", headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ status, note: note.value }),
              });
              card.remove();
              setText("#catalogAdminQueueStatus", "تطبیق بررسی شد. برای مشاهده موارد باقی‌مانده به‌روزرسانی کن.");
            } catch (error) { setText("#catalogAdminQueueStatus", error.message); button.disabled = false; }
          });
          actions.append(button);
        }
        card.append(title, match, meta, note, actions); target.append(card);
      }
    } catch (error) { setText("#catalogAdminQueueStatus", error.message); }
  };
  $("#catalogReloadQueue").addEventListener("click", loadQueue);
  loadQueue();
})();
