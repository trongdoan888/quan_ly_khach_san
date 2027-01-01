pipeline {
    agent any
    
    environment {
        HARBOR_URL = '10.19.18.58'
        HARBOR_PROJECT = 'hotel-reservation'
        REPO_URL = 'https://github.com/trongdoan888/quan_ly_khach_san.git'
    }
    
    stages {
        stage('Checkout from GitHub') {
            steps {
                git branch: 'main',
                    url: "${REPO_URL}"
            }
        }
        
        stage('Build Backend Docker Image') {
            steps {
                sh 'docker build -t hotel-reservation-backend:${BUILD_NUMBER} ./backend'
            }
        }
        
        stage('Build Frontend Docker Image') {
            steps {
                sh 'docker build -t hotel-reservation-frontend:${BUILD_NUMBER} ./frontend'
            }
        }
        
        stage('Push to Harbor') {
            steps {
                withCredentials([usernamePassword(
                    credentialsId: 'harbor-credentials',
                    usernameVariable: 'HARBOR_USER',
                    passwordVariable: 'HARBOR_PASS'
                )]) {
                    sh '''
                        echo "$HARBOR_PASS" | docker login ${HARBOR_URL} -u "$HARBOR_USER" --password-stdin
                        docker tag hotel-reservation-backend:${BUILD_NUMBER} ${HARBOR_URL}/${HARBOR_PROJECT}/hotel-reservation-backend:${BUILD_NUMBER}
                        docker tag hotel-reservation-frontend:${BUILD_NUMBER} ${HARBOR_URL}/${HARBOR_PROJECT}/hotel-reservation-frontend:${BUILD_NUMBER}
                        docker tag hotel-reservation-backend:${BUILD_NUMBER} ${HARBOR_URL}/${HARBOR_PROJECT}/hotel-reservation-backend:latest
                        docker tag hotel-reservation-frontend:${BUILD_NUMBER} ${HARBOR_URL}/${HARBOR_PROJECT}/hotel-reservation-frontend:latest
                        docker push ${HARBOR_URL}/${HARBOR_PROJECT}/hotel-reservation-backend:${BUILD_NUMBER}
                        docker push ${HARBOR_URL}/${HARBOR_PROJECT}/hotel-reservation-frontend:${BUILD_NUMBER}
                        docker push ${HARBOR_URL}/${HARBOR_PROJECT}/hotel-reservation-backend:latest
                        docker push ${HARBOR_URL}/${HARBOR_PROJECT}/hotel-reservation-frontend:latest
                    '''
                }
            }
        }
        
        stage('Deploy to Production') {
            steps {
                withCredentials([usernamePassword(
                    credentialsId: 'harbor-credentials',
                    usernameVariable: 'HARBOR_USER',
                    passwordVariable: 'HARBOR_PASS'
                ), file(credentialsId: 'hotel-env', variable: 'ENV_FILE')]) {
                    sh '''
                        echo "$HARBOR_PASS" | docker login ${HARBOR_URL} -u "$HARBOR_USER" --password-stdin
                        docker-compose --env-file "$ENV_FILE" pull
                        docker-compose --env-file "$ENV_FILE" up -d
                    '''
                }
            }
        }
    }
    
    post {
        success {
            echo 'Deployment successful!'
        }
        failure {
            echo 'Deployment failed!'
        }
    }
}