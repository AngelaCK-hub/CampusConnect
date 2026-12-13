release: FLASK_APP=run.py flask db upgrade
web: gunicorn --bind 0.0.0.0:$PORT --workers 2 run:app
