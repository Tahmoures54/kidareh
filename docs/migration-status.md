# وضعیت مهاجرت معماری

| حوزه | وضعیت |
|---|---|
| اسکلت API v1 | ایجاد شده؛ هنوز ثبت نشده |
| اسکلت Web routes | ایجاد شده؛ هنوز ثبت نشده |
| اسکلت ماژول‌های دامنه | ایجاد شده؛ بخشی از Repositoryهای حساب، آگهی و فروشگاه با ORM فعال شده‌اند؛ Routeهای قدیمی هنوز مرجع HTTP هستند |
| SQLAlchemy 2.x Engine | فعال در Application Factory و مسیر اجرای تمام queryهای برنامه |
| SQLAlchemy DeclarativeBase / Session | پیاده‌سازی و فعال |
| نگاشت ORM | ۱۹ جدول دامنه پس از schema bootstrap نگاشت می‌شوند؛ FTS shadow tables مستثنا هستند |
| Repositoryهای ORM | حساب، آگهی، فروشگاه و Repository پایه پیاده‌سازی شده‌اند |
| SQLite | از runtime برنامه حذف شده؛ فقط چند fixture تست قدیمی در حال پاک‌سازی هستند |
| Alembic | پیکربندی شده؛ baseline اولیه غیرمخرب اضافه شده؛ migrationهای تغییر schema بعدی باید با بازبینی ایجاد شوند |
| PostgreSQL | تنها backend مجاز اجرای برنامه با `DATABASE_URL`؛ CI آزمون PostgreSQL 16 را اجرا می‌کند |
| Object Storage | Vercel Blob برای تصاویر جدید آگهی‌ها فعال؛ مسیر محلی برای توسعه و Liara حفظ شده |
| Redis / Queue | هنوز فعال نشده |
| قالب‌ها و static | در مسیر قدیمی و فعال باقی مانده‌اند |

**وضعیت این مرحله:** تمام Routeها و اسکریپت‌هایی که از `get_connection()` استفاده می‌کنند اکنون از Engine/Connection مدیریت‌شده توسط SQLAlchemy 2.x استفاده می‌کنند؛ وابستگی مستقیم Routeها به اتصال `sqlite3` حذف شده است. برای سازگاری کم‌ریسک، queryهای قدیمی فعلاً از `exec_driver_sql()` در یک adapter استفاده می‌کنند و ردیف‌ها همان رفتار `sqlite3.Row` را دارند. کد جدید باید از ORM Session و Repository استفاده کند. SQLite دیگر backend برنامه نیست؛ مسیر قفل مهاجرت از advisory lock خود PostgreSQL استفاده می‌کند. تبدیل تدریجی SQL متنی به ORM در سرویس‌های دامنه، مرحله بعدی بهینه‌سازی است؛ اما runtime دیگر برای queryهای Route به اتصال مستقیم sqlite3 وابسته نیست.

## به‌روزرسانی مرحله سخت‌سازی انتشار

- خواندن هویت کاربر جاری (`current_user`) به ORM و `select()` منتقل شد؛ Repository حساب متد `by_id` و سرویس حساب APIهای خواندن را ارائه می‌کنند.
- سرویس query آگهی برای استفاده غیر HTTP از Repository ORM ایجاد شد.
- تنظیمات Gunicorn به فایل مستقل منتقل شد و `Procfile` اکنون از آن استفاده می‌کند.
- وابستگی `python-dotenv` و `waitress` به نیازمندی‌های Runtime افزوده شد تا بارگذاری `.env` و اجرای ویندوز پوشش داده شود؛ `pytest` فقط در `requirements-dev.txt` نصب می‌شود.
- تنظیمات reverse proxy، Secure Cookie، حداقل طول کلید نشست و اندازه آپلود سخت‌گیرانه‌تر شدند.
- در همه محیط‌ها دیتابیس باید PostgreSQL باشد؛ فایل‌های تصویر از storage پیکربندی‌شده استفاده می‌کنند.
- اسکریپت `scripts/check_production.py` برای پیش‌بررسی تنظیمات و بررسی سلامت PostgreSQL استفاده می‌شود.
- تست‌های مستقل preflight/backup/restore در محیط فعلی ۲۰ مورد موفق شدند؛ بازتاب ORM روی ۱۸ جدول و SELECT روی جداول users/stores/listings نیز مستقلاً آزمایش شد.
- GitHub Actions اکنون مجموعهٔ کامل آزمون‌های Flask را همراه PostgreSQL 16 اجرا می‌کند؛ آزمون‌های برنامه و PostgreSQL روی شاخهٔ سخت‌سازی موفق شده‌اند. Vercel Preview و Production نیز برای سلامت DB و APIهای عمومی smoke test شده‌اند. ارسال SMS واقعی، خرید/پرداخت واقعی، بازیابی backup و آزمون end-to-end با کاربر واقعی هنوز انجام نشده‌اند.


## وضعیت اتصال‌های Vercel

- Neon به پروژه Vercel متصل است. برنامه اکنون PostgreSQL را به‌عنوان تنها backend اجرایی می‌پذیرد؛ `DATABASE_URL` باید در Environmentهای Preview و Production تنظیم باشد.
- Vercel Blob با نام `kidareh-listing-images` در منطقه `fra1` ایجاد و به پروژه متصل شده است.
- آپلود تصاویر جدید روی Vercel از طریق SDK رسمی `vercel-blob` به Blob انجام می‌شود؛ آدرس عمومی Blob در فیلد `image_path` ذخیره می‌شود.
- در توسعه محلی و Liara، مسیر آپلود باید پایدار یا به Object Storage متصل باشد.
- آگهی‌های قدیمی با مسیر `/static/uploads/` همچنان قابل نمایش و حذف هستند. هیچ تصویر قدیمی به‌صورت گروهی منتقل یا پاک نشده است.
- شکست آپلود Blob در Vercel با پاسخ 503 مدیریت می‌شود و برنامه به فایل‌سیستم موقت Vercel fallback نمی‌کند.

**وضعیت دیتابیس:** وجود `DATABASE_URL` در تنظیمات Vercel و پاسخ سالم `/api/health` اتصال PostgreSQL را تأیید می‌کند؛ اما صفر بودن کالا و فروشگاه به معنی خالی بودن کل دیتابیس نیست. پیش از هر انتشار تغییردهندهٔ schema، backup کامل PostgreSQL و بازیابی آزمایشی در دیتابیس جداگانه الزامی است. جزئیات در [دروازهٔ ایمنی مهاجرت PostgreSQL](postgresql-migration-gate.md) آمده است.
