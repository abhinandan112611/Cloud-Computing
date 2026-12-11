def handle(event, context):
    return {
        "statusCode": 200,
        "body": {
            "message": "Hello from Serverless Computing!",
            "platform": "OpenFaaS",
            "orchestration": "Kubernetes",
            "function": "hello-cloud"
        }
    }
