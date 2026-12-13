"""Add Studio to the existing branch without replacing its API or UI."""
from elliot.main import app  # existing recovered competition-branch application
from .api import create_app
app.mount('/studio',create_app(),name='elliot-studio')
