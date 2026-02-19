"""AWS Lambda entry point — wraps the FastAPI app with Mangum.

This module is the handler target for the Lambda function:
    handler = lambda_handler.handler

Mangum translates API Gateway / Function URL / ALB events into ASGI
requests that FastAPI can process, then converts the ASGI response back
into the Lambda return format.
"""

from mangum import Mangum

from src.main import app

handler = Mangum(app, lifespan="off")
