// Optional Jenkins Declarative Pipeline Template for okf-flow (Company Internal Jenkins)
pipeline {
  agent any

  stages {
    stage('Language Lint & Unit Tests') {
      steps {
        sh '''
          if [ -f "pyproject.toml" ]; then
            pytest -q
          elif [ -f "go.mod" ]; then
            go test -race ./...
          elif [ -f "pom.xml" ]; then
            mvn -B test
          elif [ -f "package.json" ]; then
            npm ci && npm test
          fi
        '''
      }
    }

    stage('Security & Diff Hygiene') {
      steps {
        sh '''
          git status --short
          echo "okf-flow Jenkins verification stage completed."
        '''
      }
    }
  }
}
