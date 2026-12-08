pipeline {
    agent any

    options {
        timestamps()
        disableConcurrentBuilds()
    }

    environment {
        // Configure PostgreSQL and Redis as services reachable from the Jenkins agent.
        POSTGRES_DB = 'library_recommondation'
        POSTGRES_USER = 'postgres'
        POSTGRES_PASSWORD = 'postgres'
        POSTGRES_HOST = '127.0.0.1'
        POSTGRES_PORT = '5432'
        POSTGRES_SSLMODE = 'disable'
        REDIS_URL = 'redis://127.0.0.1:6379/1'
        DJANGO_SECRET_KEY = 'jenkins-ci-only-secret-key'
        DJANGO_ENV = 'development'
        DEBUG = 'False'
        EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
    }

    stages {
        stage('Frontend') {
            steps {
                dir('frontend') {
                    sh 'npm ci'
                    sh 'npm run lint'
                    sh 'npm run build'
                }
            }
        }

        stage('Backend') {
            steps {
                sh 'python3 -m venv .venv'
                sh '.venv/bin/pip install --upgrade pip'
                sh '.venv/bin/pip install -r backend/requirements.txt'
                sh '.venv/bin/python backend/manage.py check'
                sh '.venv/bin/pytest'
            }
        }
    }

    post {
        always {
            sh 'rm -rf .venv'
            deleteDir()
        }
    }
}
