web: sh -c 'python init_db.py && gunicorn --bind :$PORT --workers ${WEB_CONCURRENCY:-2} --threads 2 --timeout 60 app:app'
