# Shende Industries / PatilOne Enterprise Backend (Django REST Framework + SQLite3)

## Setup & Run
```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_db
python manage.py runserver 0.0.0.0:5000
```

## API Docs
- Health Check: `GET /health` or `GET /api/health`
- OpenAPI Schema: `GET /api/schema`
- Swagger UI: `GET /api/docs`

## Default Demo Credentials (password: `password123`)
- Admin: `admin@shendeindustries.com`
- HR: `hr@shendeindustries.com`
- Manager: `manager@shendeindustries.com`
- Employee: `employee@shendeindustries.com`
