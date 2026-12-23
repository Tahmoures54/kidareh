# دروازهٔ ایمنی PostgreSQL و بازیابی

## وضعیت فعلی

تغییر PostgreSQL-only در PR شمارهٔ ۳۵ ادغام شده است. commit ادغام:
`439aab9b24f682c7974f4622543e5e479e7db748`

استقرار Production مربوط به این commit در Vercel وضعیت `READY` دارد. این واقعیت به معنی اجرای موفق backup/restore rehearsal نیست؛ چنین بازیابی مستقلی در این بازبینی انجام نشده است.

صفر بودن کالاها و فروشگاه‌ها در API فقط خالی بودن این دو مجموعه را نشان می‌دهد. تا وقتی همهٔ جدول‌ها و مقصد دیتابیس بررسی نشده‌اند، از فرض خالی بودن کل دیتابیس برای مجاز دانستن حذف یا بازسازی استفاده نکنید.

## جداسازی محیط

در بررسی تنظیمات Vercel، متغیر `DATABASE_URL` برای Preview و Production مشترک بود و مقصد مستقل Preview اثبات نشد. هیچ migration یا عملیات نوشتنی آزمایشی روی Preview اجرا نکنید تا یک دیتابیس آزمایشی مستقل تعریف و تأیید شود.

## بازیابی ایمن

پیش از هر تغییر schema بعدی یا اقدام بازیابی:
1. مقصد دقیق دیتابیس و پروژه/branch را با داشبورد Neon یا ارائه‌دهندهٔ PostgreSQL تأیید کنید.
2. backup کامل با قالب مناسب تهیه کنید و خارج از مخزن امن نگه دارید.
3. backup را به یک دیتابیس/branch موقت مستقل restore کنید.
4. موفقیت restore، نسخهٔ Alembic و شمارش رکورد جدول‌های مهم را بررسی کنید.
5. فقط روی محیط آزمایشی مستقل migration و مسیرهای کاربردی را اجرا کنید.
6. برای Production برنامهٔ بازگشت و بازهٔ نگهداری backup داشته باشید.

نمونهٔ فرمان backup (پس از تأیید مقصد و نصب ابزار PostgreSQL):

```bash
pg_dump --format=custom --no-owner --no-acl "$DATABASE_URL" > kidareh-pre-change.dump
pg_restore --list kidareh-pre-change.dump
```

restore فقط به مقصد آزمایشی خالی و مستقل انجام شود؛ از `pg_restore --clean` روی Production استفاده نکنید.

## Migration شمارهٔ 0004

Revision `0004_double_precision` ستون‌های حساس را از `REAL` به `DOUBLE PRECISION` ارتقا می‌دهد. downgrade آن عمداً پشتیبانی نمی‌شود؛ بازگشت نیازمند restore از backup تأییدشده است. چون این revision در main ادغام شده و deploy شده، پیش از migrationهای بعدی باید وضعیت واقعی `alembic_version` در دیتابیس بررسی شود.

## ممنوعیت‌های عملیاتی

- Secretها را در گزارش، Issue یا Git چاپ نکنید.
- مقصد Preview و Production را یکی فرض نکنید.
- خالی بودن کالا/فروشگاه را خالی بودن همهٔ جدول‌ها تلقی نکنید.
- تست destructive یا restore را روی دیتابیس Production اجرا نکنید.
