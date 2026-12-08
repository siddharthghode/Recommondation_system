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
        DJANGO_TESTING = 'true'
        DEBUG = 'False'
        EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
    }

    stages {
        stage('Frontend') {
            steps {
                dir('frontend') {
                    sh '''
                        if command -v npm >/dev/null 2>&1; then
                            npm ci
                            npm run lint
                            npm run build
                        else
                            tar -cf - --exclude=node_modules --exclude=dist . | \
                                docker run --rm -i -w /app node:22-alpine sh -c 'tar -xf - && npm ci && npm run lint && npm run build'
                        fi
                    '''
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
