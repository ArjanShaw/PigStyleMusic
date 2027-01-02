import string
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

import requests
import base64
from plaid.model.country_code import CountryCode
from plaid.model.products import Products
from flask import Flask, jsonify, request, session, redirect, send_from_directory
from flask_cors import CORS
import sqlite3
from datetime import datetime, timedelta, date
import hashlib
import secrets
import re
import logging
from logging.handlers import RotatingFileHandler
import random
import time
import urllib.parse
import json
import threading
import uuid
import time  # if not already imported

from functools import wraps
from discogs_handler import DiscogsHandler 
import hmac
import traceback
import subprocess
import os
import discogs_client
from flask import session, request, jsonify
from functools import wraps
from werkzeug.utils import secure_filename
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime
import re

# ===== NEW IMPORTS FOR ACCOUNTING =====
from decimal import Decimal
import csv
import io

# ===== NEW IMPORTS FOR PLAID =====
import plaid
from plaid.api import plaid_api
from plaid.model.transactions_get_request import TransactionsGetRequest
from plaid.model.transactions_get_request_options import TransactionsGetRequestOptions
from plaid.model.link_token_create_request import LinkTokenCreateRequest
from plaid.model.link_token_create_request_user import LinkTokenCreateRequestUser
from plaid.model.item_public_token_exchange_request import ItemPublicTokenExchangeRequest
from flask import send_from_directory

from ftplib import FTP, error_perm
import socket as _socket
import zipfile

import os
import subprocess
import tempfile
import uuid
from flask import request, jsonify

FTP_HOST = os.environ.get('FTP_HOST', 'ftp.aent.com')
FTP_USER = os.environ.get('FTP_USER', 'ajrsha')
FTP_PASS = os.environ.get('FTP_PASS', '')
FTP_PORT = int(os.environ.get('FTP_PORT', 21))


AENT_CATALOG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'aent_catalog.tab')
AENT_CATALOG_REMOTE = '/datadist/aecdata12.zip'
AENT_CATALOG_MEMBER = 'aecprda12.tab'

app = Flask(__name__, 
            static_folder='static',
            static_url_path='/static')


app.secret_key = os.environ.get('FLASK_SECRET_KEY', 'a7f8e9d3c5b1n2m4k6l7j8h9g0f1d2s3')

@app.before_request
def handle_options():
    if request.method == 'OPTIONS':
        return jsonify({'status': 'ok'}), 200

# Configure upload settings for accessories
UPLOAD_FOLDER = os.path.join(os.path.dirname(__file__), 'static', 'images', 'merch')
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp', 'svg'}

# Configure upload settings for accessories
UPLOAD_FOLDER = os.path.join(os.path.dirname(__file__), 'static', 'images', 'misc')
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp', 'svg'}

# Create upload folder if it doesn't exist
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

def allowed_file(filename):
    """Check if file extension is allowed for accessory images"""
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

# Create upload folder if it doesn't exist
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# Square Configuration - ALL FROM ENVIRONMENT VARIABLES
SQUARE_ENVIRONMENT = os.environ.get('SQUARE_ENVIRONMENT')
SQUARE_LOCATION_ID = os.environ.get('SQUARE_LOCATION_ID')
SQUARE_TERMINAL_DEVICE_ID = os.environ.get('SQUARE_TERMINAL_DEVICE_ID', '0446')
SQUARE_WEBHOOK_SIGNATURE_KEY = os.environ.get('SQUARE_WEBHOOK_SIGNATURE_KEY')
SQUARE_APPLICATION_ID = os.environ.get('SQUARE_APPLICATION_ID')
SQUARE_ACCESS_TOKEN = os.environ.get('SQUARE_ACCESS_TOKEN')
DISCOGS_USER_TOKEN = os.environ.get('DISCOGS_USER_TOKEN')
DISCOGS_USER_AGENT = os.environ.get('DISCOGS_USER_AGENT')

# Gmail Configuration
GMAIL_USER = os.environ.get('GMAIL_USER', 'pigstyle.loveland@gmail.com')
GMAIL_APP_PASSWORD = os.environ.get('GMAIL_APP_PASSWORD', '')


# CORS Configuration
CORS(app, 
     supports_credentials=True,
     origins=[
         "http://localhost:8000",
         "http://127.0.0.1:8000", 
         "http://localhost:5000",
         "http://127.0.0.1:5000",
         "https://pigstylemusic.com",
         "https://www.pigstylemusic.com",
         "https://arjanshaw.github.io",
         "https://pigstylerecords.github.io"
     ],
     allow_headers=["Content-Type", "Authorization", "Accept", "Origin", "X-Requested-With"],
     expose_headers=["Content-Type", "Authorization"],
     methods=["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"])

# Database configuration
DB_PATH = os.path.join(os.path.dirname(__file__), "data", "records.db")


# ===== LOCAL format name -> Discogs format string mapping =====
# Keys are lowercased formats.name values from the local DB.
# Used as a fallback when a record has no stored discogs_release_id
# and the backend must search Discogs by catno + format.
FORMAT_TO_DISCOGS = {
    'vinyl': 'Vinyl',
    '7"': 'Vinyl',
    '10"': 'Vinyl',
    '12"': 'Vinyl',
    'lp': 'Vinyl',
    'single': 'Vinyl',
    'ep': 'Vinyl',
    '8-track': '8-Track Cartridge',
    '8 track': '8-Track Cartridge',
    '8track': '8-Track Cartridge',
    'cassette': 'Cassette',
    'tape': 'Cassette',
    'cd': 'CD',
    'shellac': 'Shellac',
    'flexi': 'Flexi-disc',
    'flexi-disc': 'Flexi-disc',
    'box set': 'Box Set',
}
FORMAT_ROOTS = {
    'vinyl':    ['vinyl', 'lp', '12"', '10"', '7"'],
    '8-track':  ['8-track', '8 track', '8track'],
    'cassette': ['cassette', 'tape'],
    'cd':       ['cd'],
    'shellac':  ['shellac'],
    'flexi':    ['flexi'],
    'box set':  ['box set'],
}
 

# Token storage and background job storage
user_tokens = {}
background_jobs = {}
square_payment_sessions = {}  # Store active payment sessions


def get_account_id(code):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT id FROM accounts WHERE code = ?', (code,))
    row = cursor.fetchone()
    conn.close()
    return row['id'] if row else None

# ==================== HELPER: GET CASH ACCOUNT BY SOURCE TYPE ====================

def get_cogs_rates():
    """Get COGS assumption rates from app_config. Raises error if not found."""
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT config_key, config_value FROM app_config WHERE config_key IN ('cogs_new_record_rate', 'cogs_used_record_rate')")
    rows = cursor.fetchall()
    conn.close()
    
    new_rate = None
    used_rate = None
    
    for row in rows:
        if row['config_key'] == 'cogs_new_record_rate':
            new_rate = float(row['config_value'])
        elif row['config_key'] == 'cogs_used_record_rate':
            used_rate = float(row['config_value'])
    
    if new_rate is None:
        raise ValueError("cogs_new_record_rate not found in app_config")
    if used_rate is None:
        raise ValueError("cogs_used_record_rate not found in app_config")
    
    return new_rate, used_rate

def get_cash_account_id(source_type):
    """
    Return the account_id for the cash account associated with the given source type.
    Mapping is stored in app_config:
        cash_account_plaid    -> account id for FNBO (e.g., '1011')
        cash_account_historic -> account id for Bluevine (e.g., '1010')
    If not set, fallback to account with code '1010'.
    """
    conn = get_db()
    cursor = conn.cursor()
    if source_type == 'plaid':
        key = 'cash_account_plaid'
    elif source_type == 'historic':
        key = 'cash_account_historic'
    else:
        # fallback to default cash account
        cursor.execute('SELECT id FROM accounts WHERE code = ?', ('1010',))
        row = cursor.fetchone()
        conn.close()
        return row['id'] if row else None

    cursor.execute('SELECT config_value FROM app_config WHERE config_key = ?', (key,))
    row = cursor.fetchone()
    conn.close()
    if row:
        try:
            acc_id = int(row['config_value'])
            # verify it exists
            conn2 = get_db()
            cur2 = conn2.cursor()
            cur2.execute('SELECT id FROM accounts WHERE id = ?', (acc_id,))
            if cur2.fetchone():
                conn2.close()
                return acc_id
            conn2.close()
        except:
            pass
    # fallback to default
    conn3 = get_db()
    cur3 = conn3.cursor()
    cur3.execute('SELECT id FROM accounts WHERE code = ?', ('1010',))
    row3 = cur3.fetchone()
    conn3.close()
    return row3['id'] if row3 else None

def get_transactions_matching_filter(search, unprocessed_only, source_type):
    # Fetch Plaid transactions
    plaid_tx = fetch_bank_transactions()
    for tx in plaid_tx:
        tx['source_type'] = 'plaid'

    # Fetch historic transactions from bank_transactions table
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT id, transaction_date as date, amount, description, processed, source
        FROM bank_transactions
        ORDER BY transaction_date DESC
    ''')
    historic_rows = cursor.fetchall()
    conn.close()
    historic_tx = []
    for row in historic_rows:
        # FIX: Map csv_import to historic
        source_val = row['source'] if row['source'] else 'csv_import'
        mapped_source = 'historic' if source_val in ('csv_import', 'historic') else source_val
        historic_tx.append({
            'id': row['id'],
            'date': row['date'],
            'amount': row['amount'] / 100.0,
            'description': row['description'],
            'processed': bool(row['processed']) if row['processed'] is not None else False,
            'source_type': mapped_source
        })

    all_tx = plaid_tx + historic_tx

    # Apply search filter
    if search:
        search_lower = search.lower()
        all_tx = [tx for tx in all_tx if search_lower in tx.get('description', '').lower()]

    # Filter by source_type if provided
    if source_type:
        all_tx = [tx for tx in all_tx if tx.get('source_type') == source_type]

    # Filter unprocessed if requested
    if unprocessed_only:
        all_tx = [tx for tx in all_tx if not tx.get('processed', False)]

    # Determine processed status and account_id for each transaction
    conn = get_db()
    cursor = conn.cursor()

    for tx in all_tx:
        tx_id = str(tx['id'])
        source_type_val = tx['source_type']
        # Get the cash account for this source type
        cash_id = get_cash_account_id(source_type_val)
        if not cash_id:
            # fallback to 1010
            cursor.execute('SELECT id FROM accounts WHERE code = ?', ('1010',))
            row = cursor.fetchone()
            cash_id = row['id'] if row else None

        # Check if a journal entry exists for this transaction
        cursor.execute('''
            SELECT je.id FROM journal_entries je
            WHERE je.source_type = ? AND je.source_id = ?
        ''', (source_type_val, tx_id))
        entry = cursor.fetchone()
        if entry:
            tx['processed'] = True
            # Get both lines
            cursor.execute('''
                SELECT jl.account_id, a.code
                FROM journal_lines jl
                JOIN accounts a ON a.id = jl.account_id
                WHERE jl.journal_entry_id = ?
            ''', (entry['id'],))
            lines = cursor.fetchall()
            # Determine which line is cash
            cash_account_id = None
            non_cash_account_id = None
            for line in lines:
                if line['account_id'] == cash_id:
                    cash_account_id = line['account_id']
                else:
                    non_cash_account_id = line['account_id']
            # If cash not found, fallback
            if not cash_account_id:
                cash_account_id = cash_id
            tx['cash_account_id'] = cash_account_id
            tx['account_id'] = non_cash_account_id
        else:
            tx['processed'] = False
            tx['account_id'] = None
            tx['cash_account_id'] = None

    conn.close()

    # Filter unprocessed if requested (again, to be safe)
    if unprocessed_only:
        all_tx = [tx for tx in all_tx if not tx.get('processed', False)]

    return all_tx

def parse_plaid_date(date_str):
    """Convert various date formats to YYYY-MM-DD."""
    if date_str is None:
        return None
    
    # If it's already a date or datetime object, convert to ISO string
    if isinstance(date_str, (date, datetime)):
        return date_str.isoformat()
    
    # Ensure it's a string
    if not isinstance(date_str, str):
        date_str = str(date_str)
    
    # Clean up common prefixes
    date_str = date_str.strip()
    
    # Try ISO format first (e.g., '2026-06-22' or '2026-06-22T...')
    try:
        return datetime.fromisoformat(date_str.replace('Z', '+00:00')).date().isoformat()
    except:
        pass
    
    # Try RFC 2822 (e.g., 'Mon, 15 Jun 2026 00:00:00 GMT')
    try:
        return datetime.strptime(date_str, '%a, %d %b %Y %H:%M:%S %Z').date().isoformat()
    except:
        pass
    
    # Try the mangled format: 'un 2-06-22' or 'ay 2-05-18'
    match = re.search(r'(\d{2})-(\d{2})-(\d{2})$', date_str)
    if match:
        month = match.group(1)
        day = match.group(2)
        year = '20' + match.group(3)
        return f"{year}-{month}-{day}"
    
    # Fallback to today
    return datetime.now().date().isoformat()


def allowed_file(filename):
    """Check if file extension is allowed for accessory images"""
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

@app.before_request
def log_request_info():
    app.logger.debug('Headers: %s', request.headers)
    app.logger.debug('Method: %s', request.method)
    app.logger.debug('URL: %s', request.url)

@app.after_request
def log_response_info(response):
    app.logger.debug('Response Status: %s', response.status)
    app.logger.debug('Response Headers: %s', response.headers)
    return response

def setup_logging():
    logs_dir = os.path.join(os.path.dirname(__file__), 'logs')
    os.makedirs(logs_dir, exist_ok=True)

    logging.basicConfig(level=logging.DEBUG)
    app.logger.setLevel(logging.DEBUG)

    file_handler = RotatingFileHandler(
        os.path.join(logs_dir, 'api.log'),
        maxBytes=1024 * 1024,
        backupCount=10
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(logging.Formatter(
        '%(asctime)s %(levelname)s: %(message)s [in %(pathname)s:%(lineno)d]'
    ))

    app.logger.addHandler(file_handler)

    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.DEBUG)
    app.logger.addHandler(console_handler)

setup_logging()

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


# ==================== FEATURE 2 HELPERS ====================

def build_location_display(parent_name, leaf_name):
    """Compose 'Bin 20/RT' from a parent row and a leaf row.
    Standalone rows (parent_name is None) return the leaf name as-is.
    """
    if not leaf_name:
        return ''
    if not parent_name:
        return leaf_name
    return f"{parent_name}/{leaf_name}"


def effective_genre_cte():
    """Return the SQL fragment for a recursive CTE that resolves each
    location's effective genre_id by walking up the parent chain.
    The first non-NULL genre_id wins.

    Yields a CTE named `location_genres(location_id, effective_genre_id, depth)`.

    Usage:
        WITH RECURSIVE {effective_genre_cte()}
        SELECT ...
    """
    return """
        location_genres(location_id, effective_genre_id, depth) AS (
            SELECT id, genre_id, 0
            FROM locations
            WHERE parent_id IS NULL
            UNION ALL
            SELECT l.id,
                   COALESCE(l.genre_id, lg.effective_genre_id),
                   lg.depth + 1
            FROM locations l
            JOIN location_genres lg ON l.parent_id = lg.location_id
        )
    """


# ==================== EMAIL HELPER FUNCTIONS ====================

def send_email(to_email, subject, body, from_name="PigStyle Music"):
    """
    Send a plain text email using Gmail SMTP
    
    Args:
        to_email (str): Recipient email address
        subject (str): Email subject line
        body (str): Plain text email body
        from_name (str): Display name for sender (default: "PigStyle Music")
    
    Returns:
        tuple: (success boolean, message string)
    """
    if not GMAIL_APP_PASSWORD:
        app.logger.error("GMAIL_APP_PASSWORD not configured - cannot send email")
        return False, "Email not configured. Please set GMAIL_APP_PASSWORD in environment."
    
    if not to_email or not subject or not body:
        return False, "Missing required email fields (to_email, subject, or body)"
    
    try:
        # Create message
        msg = MIMEMultipart()
        msg['From'] = f"{from_name} <{GMAIL_USER}>"
        msg['To'] = to_email
        msg['Subject'] = subject
        
        # Attach plain text body
        msg.attach(MIMEText(body, 'plain'))
        
        # Send via Gmail SMTP
        with smtplib.SMTP('smtp.gmail.com', 587) as server:
            server.starttls()
            server.login(GMAIL_USER, GMAIL_APP_PASSWORD)
            server.send_message(msg)
        
        app.logger.info(f"Email sent successfully to {to_email}: {subject}")
        return True, "Email sent successfully"
        
    except smtplib.SMTPAuthenticationError:
        app.logger.error("SMTP Authentication failed - check GMAIL_APP_PASSWORD")
        return False, "Authentication failed: Invalid Gmail app password"
    except smtplib.SMTPException as e:
        app.logger.error(f"SMTP error sending email: {str(e)}")
        return False, f"SMTP error: {str(e)}"
    except Exception as e:
        app.logger.error(f"Unexpected error sending email: {str(e)}")
        return False, f"Error: {str(e)}"

# ==================== SQUARE API HELPER FUNCTIONS ====================

def square_api_request(endpoint, method='GET', data=None):
    """Make direct request to Square API"""
    access_token = os.environ.get('SQUARE_ACCESS_TOKEN')
    environment = os.environ.get('SQUARE_ENVIRONMENT', 'production')
    
    if not access_token:
        return None, "SQUARE_ACCESS_TOKEN not set"
    
    if environment == 'production':
        base_url = 'https://connect.squareup.com'
    else:
        base_url = 'https://connect.squareupsandbox.com'
    
    headers = {
        'Authorization': f'Bearer {access_token}',
        'Content-Type': 'application/json',
        'Square-Version': '2026-01-22'
    }
    
    url = f"{base_url}{endpoint}"
    
    try:
        app.logger.info(f"Square API request: {method} {url}")
        
        if method == 'GET':
            response = requests.get(url, headers=headers)
        elif method == 'POST':
            response = requests.post(url, headers=headers, json=data)
        elif method == 'DELETE':
            response = requests.delete(url, headers=headers)
        else:
            return None, f"Unsupported method: {method}"
        
        app.logger.info(f"Square API response status: {response.status_code}")
        
        if response.status_code >= 400:
            error_text = response.text[:200]
            app.logger.error(f"Square API error ({response.status_code}): {error_text}")
            return None, f"Square API error ({response.status_code}): {error_text}"
        
        return response.json(), None
        
    except requests.exceptions.ConnectionError as e:
        app.logger.error(f"Square API connection error: {e}")
        return None, f"Connection error: {str(e)}"
    except Exception as e:
        app.logger.error(f"Square API request exception: {e}")
        return None, str(e)

def get_terminal_devices():
    """Get list of available Square Terminal devices using direct API call"""
    result, error = square_api_request('/v2/devices')
    
    if error:
        app.logger.error(f"Failed to get terminal devices: {error}")
        return None, error
    
    devices = result.get('devices', [])
    
    enhanced_devices = []
    for device in devices:
        enhanced_devices.append({
            'id': device.get('id'),
            'device_name': device.get('name', 'Square Terminal'),
            'status': device.get('status', 'UNKNOWN'),
            'device_type': device.get('device_type', 'TERMINAL'),
            'manufacturer': device.get('manufacturer', 'Square')
        })
    
    app.logger.info(f"Found {len(enhanced_devices)} terminal devices")
    return enhanced_devices, None
 
def create_square_terminal_checkout(
    amount_cents,
    record_ids,
    record_titles,
    reference_id=None,
    device_id=None
):
    """Create a Square Terminal checkout using a direct API call."""

    print(f"\n🔍 DEBUG - Received device_id: {device_id!r}")
    print(f"🔍 DEBUG - amount_cents: {amount_cents!r}")
    print(f"🔍 DEBUG - record_ids: {record_ids!r}")
    print(f"🔍 DEBUG - record_titles: {record_titles!r}")

    access_token = os.environ.get("SQUARE_ACCESS_TOKEN")
    environment = os.environ.get("SQUARE_ENVIRONMENT", "production")

    if not access_token:
        return None, "SQUARE_ACCESS_TOKEN not set"

    if not device_id:
        return None, "No Square Terminal device_id provided"

    # Clean device ID
    device_id = str(device_id).strip()
    if device_id.startswith("device:"):
        device_id = device_id[len("device:"):]

    print(f"🔍 DEBUG - Normalized device_id: {device_id!r}")

    if not device_id:
        return None, "Invalid Square Terminal device_id"

    base_url = (
        "https://connect.squareup.com"
        if environment == "production"
        else "https://connect.squareupsandbox.com"
    )

    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
        "Square-Version": "2026-05-20"
    }

    idempotency_key = str(uuid.uuid4())

    # Build the checkout data
    checkout_data = {
        "idempotency_key": idempotency_key,
        "checkout": {
            "amount_money": {
                "amount": int(amount_cents),
                "currency": "USD"
            },
            "device_options": {
                "device_id": device_id
            },
            "reference_id": (
                reference_id or f"pigstyle_{idempotency_key[:8]}"
            ),
            "note": (
                f"PigStyle Music: {', '.join(record_titles[:3])}"
                f"{'...' if len(record_titles) > 3 else ''}"
            )
        }
    }

    # Log the full payload
    print("\n========== SQUARE PAYLOAD ==========")
    print(json.dumps(checkout_data, indent=2))
    print("====================================\n")

    try:
        response = requests.post(
            f"{base_url}/v2/terminals/checkouts",
            headers=headers,
            json=checkout_data,
            timeout=30
        )
    except requests.RequestException as exc:
        return None, f"Unable to contact Square: {exc}"

    print("\n========== SQUARE RESPONSE ==========")
    print(f"Status Code: {response.status_code}")
    print(f"Response: {response.text}")
    print("=====================================\n")

    if response.status_code not in (200, 201):
        try:
            error_data = response.json()
            error_message = error_data.get('errors', [{}])[0].get('detail', response.text)
            return None, f"Square API error ({response.status_code}): {error_message}"
        except:
            return None, f"Square API error ({response.status_code}): {response.text}"

    return response.json(), None


def get_terminal_checkout_status(checkout_id):
    """Get the status of a terminal checkout"""
    result, error = square_api_request(f'/v2/terminals/checkouts/{checkout_id}', method='GET')
    
    if error:
        app.logger.error(f"Failed to get checkout status: {error}")
        return None, error
    
    checkout = result.get('checkout', {})
    status = checkout.get('status', 'UNKNOWN')
    
    if checkout_id in square_payment_sessions:
        square_payment_sessions[checkout_id]['status'] = status
        
        if status == 'COMPLETED':
            payment_id = checkout.get('payment_ids', [None])[0]
            if payment_id:
                square_payment_sessions[checkout_id]['payment_id'] = payment_id
    
    return checkout, None

def cancel_terminal_checkout(checkout_id):
    """Cancel a pending terminal checkout"""
    result, error = square_api_request(f'/v2/terminals/checkouts/{checkout_id}/cancel', method='POST')
    
    if error:
        app.logger.error(f"Failed to cancel checkout: {error}")
        return None, error
    
    if checkout_id in square_payment_sessions:
        square_payment_sessions[checkout_id]['status'] = 'CANCELED'
    
    return result, None

def get_payment_details(payment_id):
    """Get payment details by payment ID"""
    result, error = square_api_request(f'/v2/payments/{payment_id}')
    
    if error:
        app.logger.error(f"Failed to get payment details: {error}")
        return None, error
    
    return result.get('payment'), None

# ==================== AUTHENTICATION DECORATORS ====================

def login_required(f):
    """Decorator to require login for endpoints"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session or not session.get('logged_in'):
            return jsonify({
                'status': 'error',
                'error': 'Authentication required'
            }), 401
        return f(*args, **kwargs)
    return decorated_function

def role_required(allowed_roles):
    """Decorator to require specific role(s) for endpoints"""
    def decorator(f):
        @wraps(f)
        @login_required
        def decorated_function(*args, **kwargs):
            if session.get('role') not in allowed_roles:
                return jsonify({
                    'status': 'error',
                    'error': 'Insufficient permissions'
                }), 403
            return f(*args, **kwargs)
        return decorated_function
    return decorator

 


@app.route('/api/discogs/check-auth', methods=['GET'])
def check_discogs_auth():
    """Check if user is authenticated with Discogs"""
    return jsonify({
        'authenticated': 'discogs_access_token' in session
    })



def get_discogs_client():
    """Get authenticated Discogs client from session"""
    access_token = session.get('discogs_access_token')
    if not access_token:
        return None
    
    consumer_key = os.environ.get('DISCOGS_CONSUMER_KEY')
    consumer_secret = os.environ.get('DISCOGS_CONSUMER_SECRET')
    
    d = discogs_client.Client(
        'PigStyleMusic/1.0',
        consumer_key=consumer_key,
        consumer_secret=consumer_secret,
        token=access_token['oauth_token'],
        secret=access_token['oauth_token_secret']
    )
    return d


def require_discogs_auth(f):
    """Decorator to require Discogs authentication"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'discogs_access_token' not in session:
            return jsonify({
                'error': 'Not authenticated with Discogs',
                'auth_required': True
            }), 401
        return f(*args, **kwargs)
    return decorated_function

@app.route('/api/discogs/create-listing-single', methods=['POST'])
def create_discogs_listing_single():
    """
    Create a single listing on Discogs.

    Requires the record to have discogs_release_id set in the local DB.
    No search, no fallback. If the ID is missing, the post fails with a
    clear error so the record can be resolved manually.

    Feature 3: consigned records (consignor_id NOT NULL) are rejected.

    Price is client-supplied. No fallback markup.

    Location display string and location_index are appended to the
    Discogs listing comments as "[PIGSTYLE ID: N] | Location: <loc> | idx:<n>".

    On success, the Discogs listing_id is persisted to
    records.discogs_listing_id so the listing can be edited or deleted later.
    """
    try:
        data = request.json
        record = data.get('record', {})

        if not record:
            return jsonify({'success': False, 'error': 'No record provided'}), 400

        if not record.get('media_condition') or str(record['media_condition']).strip() == '':
            return jsonify({'success': False, 'error': 'media_condition is required'}), 400

        if not record.get('sleeve_condition') or str(record['sleeve_condition']).strip() == '':
            return jsonify({'success': False, 'error': 'sleeve_condition is required'}), 400

        if record.get('price') is None:
            return jsonify({'success': False, 'error': 'price is required'}), 400

        try:
            discogs_price = float(record['price'])
        except (TypeError, ValueError):
            return jsonify({'success': False, 'error': 'price must be a number'}), 400

        if discogs_price <= 0:
            return jsonify({'success': False, 'error': 'price must be greater than 0'}), 400

        TOKEN = os.environ.get('DISCOGS_USER_TOKEN')
        if not TOKEN:
            return jsonify({'success': False, 'error': 'Discogs token not configured'}), 500

        conn = get_db()
        cursor = conn.cursor()
        cursor.execute(
            'SELECT id, discogs_release_id, discogs_listing_id, consignor_id '
            'FROM records WHERE id = ?',
            (record['id'],)
        )
        db_record = cursor.fetchone()

        if not db_record:
            conn.close()
            return jsonify({'success': False, 'error': f'Record #{record["id"]} not found'}), 404

        # --- Feature 3: consignor gate ---
        if db_record['consignor_id'] is not None:
            conn.close()
            return jsonify({
                'success': False,
                'error': f'Record #{record["id"]} is consigned and cannot be posted to Discogs.'
            }), 400

        # --- Already-listed gate (prevents duplicate Discogs listings) ---
        if db_record['discogs_listing_id'] is not None:
            existing_id = db_record['discogs_listing_id']
            conn.close()
            return jsonify({
                'success': False,
                'error': f'Record #{record["id"]} already has Discogs listing '
                         f'#{existing_id}. Edit or delete it first.'
            }), 409

        release_id = db_record['discogs_release_id']
        if not release_id:
            conn.close()
            return jsonify({
                'success': False,
                'error': f'Record #{record["id"]} has no discogs_release_id. '
                         f'Resolve the Discogs release for this record before posting.'
            }), 400

        headers = {
            'Authorization': f'Discogs token={TOKEN}',
            'User-Agent': 'PigStyleMusic/1.0'
        }

        # --- Build comments with PIGSTYLE ID, location, and index ---
        comments = f"[PIGSTYLE ID: {record['id']}]"

        loc_bits = []
        if record.get('location'):
            loc_bits.append(str(record.get('location')).strip())
        if record.get('location_index') is not None:
            loc_bits.append(f"idx:{record.get('location_index')}")
        if loc_bits:
            comments += f" | Location: {' | '.join(loc_bits)}"

        if record.get('notes'):
            comments += f" | {record.get('notes')}"

        listing_data = {
            "release_id": release_id,
            "condition": record.get('media_condition'),
            "sleeve_condition": record.get('sleeve_condition'),
            "price": discogs_price,
            "status": "For Sale",
            "comments": comments
        }

        app.logger.info(
            f"Creating listing for release {release_id} at ${discogs_price} "
            f"(Record #{record['id']}) — comments: {comments[:200]}"
        )

        listing_response = requests.post(
            "https://api.discogs.com/marketplace/listings",
            headers=headers,
            json=listing_data
        )

        if listing_response.status_code in (200, 201):
            listing_result = listing_response.json()
            listing_id = listing_result.get('listing_id')
            discogs_url = f"https://www.discogs.com/sell/item/{listing_id}"

            # --- Persist the listing_id so the listing can be managed later ---
            try:
                cursor.execute(
                    'UPDATE records SET discogs_listing_id = ? WHERE id = ?',
                    (listing_id, record['id'])
                )
                conn.commit()
            except Exception as db_err:
                app.logger.error(
                    f"Discogs listing {listing_id} created for record #{record['id']} "
                    f"but DB update failed: {db_err}"
                )
                conn.rollback()
                conn.close()
                # The Discogs listing exists — surface that so it can be
                # reconciled manually rather than silently orphaned.
                return jsonify({
                    'success': False,
                    'error': f'Discogs listing #{listing_id} was created but could not be '
                             f'saved locally: {db_err}. Reconcile record #{record["id"]} manually.',
                    'listing_id': listing_id,
                    'listing_url': discogs_url
                }), 500

            conn.close()

            return jsonify({
                'success': True,
                'listing_id': listing_id,
                'listing_url': discogs_url,
                'release_id': release_id,
                'price': discogs_price,
                'record_id': record['id']
            })
        else:
            conn.close()
            error_text = listing_response.text[:500]
            return jsonify({
                'success': False,
                'error': f'Discogs API error: {error_text}'
            }), listing_response.status_code

    except Exception as e:
        app.logger.error(f"Error creating listing: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/admin/orders', methods=['GET', 'OPTIONS'])
def get_admin_orders():
    """Get all orders for admin panel"""
    if request.method == 'OPTIONS':
        return jsonify({'status': 'ok'}), 200
    
    try:
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 20, type=int)
        status = request.args.get('status', 'all')
        search = request.args.get('search', '').strip()
        
        offset = (page - 1) * per_page
        
        conn = get_db()
        cursor = conn.cursor()
        
        # FIXED: Removed the problematic GROUP BY - get item_count separately if needed
        query = '''
            SELECT o.*
            FROM orders o
            WHERE 1=1
        '''
        params = []
        
        if status != 'all':
            query += ' AND o.order_status = ?'
            params.append(status)
        
        if search:
            query += ' AND (o.order_number LIKE ? OR o.customer_name LIKE ? OR o.customer_email LIKE ?)'
            search_term = f'%{search}%'
            params.extend([search_term, search_term, search_term])
        
        query += ' ORDER BY o.created_at DESC LIMIT ? OFFSET ?'
        params.extend([per_page, offset])
        
        cursor.execute(query, params)
        orders = cursor.fetchall()
        
        # Get total count separately
        count_query = 'SELECT COUNT(*) as total FROM orders WHERE 1=1'
        count_params = []
        if status != 'all':
            count_query += ' AND order_status = ?'
            count_params.append(status)
        
        cursor.execute(count_query, count_params)
        total = cursor.fetchone()['total']
        
        conn.close()
        
        orders_list = []
        for order in orders:
            order_dict = dict(order)
            # Get item count for each order
            conn2 = get_db()
            cur2 = conn2.cursor()
            cur2.execute('SELECT COUNT(*) as item_count FROM order_items WHERE order_id = ?', (order_dict['id'],))
            item_count = cur2.fetchone()['item_count']
            conn2.close()
            order_dict['item_count'] = item_count
            orders_list.append(order_dict)
        
        return jsonify({
            'status': 'success',
            'orders': orders_list,
            'total': total,
            'page': page,
            'per_page': per_page,
            'total_pages': (total + per_page - 1) // per_page if total > 0 else 1
        })
        
    except Exception as e:
        app.logger.error(f"Error getting admin orders: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


# ==================== ADMIN ORDERS DETAIL ENDPOINTS ====================

@app.route('/api/admin/orders/<order_id>', methods=['GET', 'OPTIONS'])
@login_required
@role_required(['admin'])
def get_admin_order_detail(order_id):
    """Get detailed order information"""
    if request.method == 'OPTIONS':
        return jsonify({'status': 'ok'}), 200
    
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT * FROM orders WHERE id = ?', (order_id,))
        order = cursor.fetchone()
        
        if not order:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Order not found'}), 404
        
        cursor.execute('SELECT * FROM order_items WHERE order_id = ?', (order_id,))
        items = cursor.fetchall()
        
        conn.close()
        
        return jsonify({
            'status': 'success',
            'order': dict(order),
            'items': [dict(item) for item in items]
        })
        
    except Exception as e:
        app.logger.error(f"Error getting order detail: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500



@app.route('/api/admin/orders/stats', methods=['GET', 'OPTIONS'])
def get_admin_orders_stats():
    """Get order statistics for admin panel"""
    if request.method == 'OPTIONS':
        response = jsonify({'status': 'ok'})
        response.headers.add('Access-Control-Allow-Origin', 'http://localhost:8000')
        response.headers.add('Access-Control-Allow-Headers', 'Content-Type,Authorization')
        response.headers.add('Access-Control-Allow-Methods', 'GET,POST,PUT,DELETE,OPTIONS')
        response.headers.add('Access-Control-Allow-Credentials', 'true')
        return response, 200
    
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        # Total orders
        cursor.execute('SELECT COUNT(*) as total FROM orders')
        total = cursor.fetchone()['total']
        
        # Total revenue from paid orders
        cursor.execute("SELECT COALESCE(SUM(total), 0) as revenue FROM orders WHERE payment_status = 'paid'")
        revenue = cursor.fetchone()['revenue']
        
        # Pending orders
        cursor.execute("SELECT COUNT(*) as pending FROM orders WHERE order_status = 'pending'")
        pending = cursor.fetchone()['pending']
        
        # Paid orders
        cursor.execute("SELECT COUNT(*) as paid FROM orders WHERE payment_status = 'paid'")
        paid = cursor.fetchone()['paid']
        
        conn.close()
        
        return jsonify({
            'status': 'success',
            'stats': {
                'total_orders': total,
                'total_revenue': float(revenue),
                'pending_orders': pending,
                'paid_orders': paid
            }
        })
        
    except Exception as e:
        app.logger.error(f"Error getting order stats: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/stats/sales-over-time-discogs', methods=['GET'])
def get_sales_over_time_discogs_stats():
    """Get daily sales revenue for Discogs sales (status_id = 4)"""
    conn = get_db()
    cursor = conn.cursor()
    
    # Get daily sales data for Discogs listed/sold records (status_id = 4)
    cursor.execute('''
        SELECT 
            date_sold as date,
            SUM(store_price) as total_revenue
        FROM records
        WHERE status_id = 4 AND date_sold IS NOT NULL
        GROUP BY date_sold
        ORDER BY date_sold ASC
    ''')
    
    results = cursor.fetchall()
    conn.close()
    
    dates = [row['date'] for row in results]
    revenue = [float(row['total_revenue'] or 0) for row in results]
    
    return jsonify({
        'status': 'success',
        'dates': dates,
        'revenue': revenue
    })

@app.route('/api/checkout/process', methods=['POST'])
def process_checkout():
    """Create a Square payment link for either records or accessories.
    $0 orders (100% discount or gift-card tender) are persisted without a
    Square payment link. Negative totals are always rejected."""
    try:
        data = request.json
        items = data.get('items', [])
        item_type = data.get('item_type', 'record')
        shipping = data.get('shipping')
        subtotal = data.get('subtotal', 0)
        total = data.get('total', 0)

        order_id = str(uuid.uuid4())
        date_str = datetime.now().strftime('%Y%m%d')
        random_chars = ''.join(random.choices(string.ascii_uppercase + string.digits, k=4))
        order_number = f"PS-{date_str}-{random_chars}"

        # An order must have items. A negative total is never valid.
        if not items:
            return jsonify({'status': 'error', 'error': 'Invalid cart data'}), 400
        try:
            total = float(total)
        except (TypeError, ValueError):
            return jsonify({'status': 'error', 'error': 'Invalid total'}), 400
        if total < 0:
            return jsonify({'status': 'error', 'error': 'Invalid cart data (negative total)'}), 400

        is_zero_order = total <= 0

        access_token = os.environ.get('SQUARE_ACCESS_TOKEN')
        location_id = os.environ.get('SQUARE_LOCATION_ID')

        # A $0 order needs no Square payment link, so Square config is not required.
        if not is_zero_order and (not access_token or not location_id):
            return jsonify({'status': 'error', 'error': 'Payment system not configured'}), 500

        line_items = []
        item_ids = []
        record_descriptions = []

        def trim_string(s, max_length=50):
            if not s:
                return ''
            s = str(s)
            if len(s) <= max_length:
                return s
            return s[:max_length-3] + '...'

        for item in items:
            if item_type == 'accessory':
                item_name = item.get('description') or item.get('title', 'Merchandise')
                barcode = item.get('bar_code') or 'NO-BARCODE'
                trimmed_name = trim_string(item_name)
                record_descriptions.append(f"{barcode} | ACC: {trimmed_name}")
                display_name = item_name
            else:
                barcode = item.get('barcode') or item.get('bar_code') or 'NO-BARCODE'
                artist = item.get('artist', 'Unknown Artist')
                title = item.get('title', 'Unknown Title')
                trimmed_artist = trim_string(artist)
                trimmed_title = trim_string(title)
                record_descriptions.append(f"{barcode} | {trimmed_artist} | {trimmed_title}")
                artist_name = item.get('artist', '')
                item_name = item.get('title', 'Unknown')
                if artist_name:
                    display_name = f"{artist_name} - {item_name}"
                else:
                    display_name = item_name

            line_items.append({
                "name": display_name,
                "quantity": str(item.get('quantity', 1)),
                "base_price_money": {"amount": int(round(float(item.get('price', 0)) * 100)), "currency": "USD"}
            })

            item_id = item.get('copy_id') or item.get('accessory_id') or item.get('id')
            if item_id:
                item_ids.append(str(item_id))

        if shipping and shipping.get('amount', 0) > 0:
            line_items.append({
                "name": "Shipping",
                "quantity": "1",
                "base_price_money": {"amount": int(round(shipping.get('amount', 0) * 100)), "currency": "USD"}
            })

        tax_amount = data.get('tax', 0)
        if tax_amount and float(tax_amount) > 0:
            line_items.append({
                "name": "Sales Tax",
                "quantity": "1",
                "base_price_money": {"amount": int(round(float(tax_amount) * 100)), "currency": "USD"}
            })

        formatted_note = " || ".join(record_descriptions)
        if len(formatted_note) > 500:
            formatted_note = formatted_note[:497] + "..."

        metadata = {'order_id': str(order_id), 'order_number': order_number, 'item_type': item_type, 'item_ids': json.dumps(item_ids)}

        # ----- $0 path: no Square payment link -----
        if is_zero_order:
            if item_type != 'accessory':
                _persist_checkout_order(
                    order_id, order_number, items, subtotal, data, shipping, total,
                    square_checkout_id=None, square_order_id=None,
                    payment_status='paid'
                )
            return jsonify({
                'status': 'success',
                'checkout_url': None,
                'order_id': order_id,
                'order_number': order_number,
                'square_order_id': None,
                'zero_total': True
            }), 200

        # ----- Normal path: Square payment link -----
        headers = {
            'Authorization': f'Bearer {access_token}',
            'Content-Type': 'application/json',
            'Square-Version': '2026-01-22'
        }

        referer = request.headers.get('Referer', '')
        origin = request.headers.get('Origin', '')
        host = request.headers.get('Host', '')

        if 'localhost' in referer or 'localhost' in origin or 'localhost' in host:
            redirect_url = f"http://localhost:8000/?status=completed&order_id={order_id}"
        else:
            redirect_url = f"https://www.pigstylemusic.com/?status=completed&order_id={order_id}"

        payload = {
            "idempotency_key": str(uuid.uuid4()),
            "order": {"location_id": location_id, "line_items": line_items, "reference_id": str(order_id)},
            "payment_note": formatted_note,
            "metadata": metadata,
            "checkout_options": {"redirect_url": redirect_url}
        }

        response = requests.post(
            'https://connect.squareup.com/v2/online-checkout/payment-links',
            headers=headers, json=payload
        )

        if response.status_code != 200:
            app.logger.error(f"Square error: {response.status_code} - {response.text}")
            return jsonify({'status': 'error', 'error': 'Failed to create payment link'}), 400

        result = response.json()
        payment_link = result.get('payment_link', {})
        checkout_url = payment_link.get('url')
        square_order_id = payment_link.get('order_id')

        if not square_order_id or not checkout_url:
            return jsonify({'status': 'error', 'error': 'Missing required data from Square'}), 500

        if item_type == 'accessory':
            return jsonify({
                'status': 'success', 'checkout_url': checkout_url,
                'order_id': order_id, 'order_number': order_number,
                'square_order_id': square_order_id
            }), 200

        _persist_checkout_order(
            order_id, order_number, items, subtotal, data, shipping, total,
            square_checkout_id=payment_link.get('id'),
            square_order_id=square_order_id,
            payment_status='pending'
        )

        return jsonify({
            'status': 'success', 'checkout_url': checkout_url,
            'order_id': order_id, 'order_number': order_number,
            'square_order_id': square_order_id
        }), 200

    except Exception as e:
        app.logger.error(f"Checkout error: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': f'Server error: {str(e)}'}), 500


def _persist_checkout_order(order_id, order_number, items, subtotal, data, shipping,
                            total, square_checkout_id, square_order_id, payment_status):
    """Insert the order + order_items rows for a record checkout."""
    conn = get_db()
    cursor = conn.cursor()
    shipping_method = shipping.get('method', 'pickup') if shipping else 'pickup'
    shipping_cost = float(shipping.get('amount', 0)) if shipping else 0
    try:
        cursor.execute("BEGIN TRANSACTION")
        cursor.execute('''
            INSERT INTO orders (id, order_number, customer_name, customer_email, shipping_method,
            shipping_address_line1, shipping_address_line2, shipping_city, shipping_state, shipping_zip,
            shipping_country, shipping_cost, subtotal, tax, total, square_checkout_id, square_order_id,
            payment_status, order_status, notes, created_at, updated_at, notified, channel)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 0, 'website')
        ''', (order_id, order_number, data.get('customer_name', 'Walk-in Customer'),
              data.get('customer_email', ''), shipping_method, data.get('address', ''),
              data.get('apt', ''), data.get('city', ''), data.get('state', ''), data.get('zip', ''),
              data.get('country', 'USA'), shipping_cost, subtotal, data.get('tax', 0), total,
              square_checkout_id, square_order_id, payment_status,
              'completed' if payment_status == 'paid' else 'pending',
              data.get('notes', '')))

        for item in items:
            cursor.execute('''
                INSERT INTO order_items (order_id, record_id, record_title, record_artist, record_condition, price_at_time, created_at)
                VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ''', (order_id, item.get('copy_id'), item.get('title'), item.get('artist'),
                  item.get('condition'), float(item.get('price') or 0)))

        conn.commit()
        app.logger.info(f"✅ Order {order_id} created (payment_status={payment_status})")
    except Exception as e:
        conn.rollback()
        app.logger.error(f"Error creating order: {str(e)}")
        app.logger.error(traceback.format_exc())
    finally:
        conn.close()

# ==================== SQUARE TERMINAL ENDPOINTS ====================

@app.route('/api/square/terminals', methods=['GET'])
@login_required
@role_required(['admin'])
def api_get_terminals():
    """Get list of available Square Terminal devices"""
    try:
        headers = {
            'Authorization': f'Bearer {os.environ.get("SQUARE_ACCESS_TOKEN")}',
            'Content-Type': 'application/json',
            'Square-Version': '2026-01-22'
        }
        
        response = requests.get('https://connect.squareup.com/v2/devices', headers=headers)
        data = response.json()
        
        if response.status_code != 200:
            return jsonify({'status': 'error', 'message': str(data)}), 400
        
        devices = data.get('devices', [])
        enhanced_devices = []
        
        for device in devices:
            device_id = device.get('id')
            attributes = device.get('attributes', {})
            device_name = attributes.get('name', 'Square Terminal')
            status_obj = device.get('status', {})
            raw_status = status_obj.get('category', 'UNKNOWN')
            
            # IMPROVED: Check actual connectivity from components
            components = device.get('components', [])
            has_active_wifi = False
            has_active_ethernet = False
            
            for component in components:
                if component.get('type') == 'WIFI':
                    wifi_details = component.get('wifi_details', {})
                    if wifi_details.get('active') == True:
                        has_active_wifi = True
                elif component.get('type') == 'ETHERNET':
                    ethernet_details = component.get('ethernet_details', {})
                    if ethernet_details.get('active') == True:
                        has_active_ethernet = True
            
            # Device is online if it has active network connection OR status is AVAILABLE
            is_online = (has_active_wifi or has_active_ethernet) or raw_status == 'AVAILABLE'
            display_status = 'ONLINE' if is_online else 'OFFLINE'
            
            enhanced_devices.append({
                'id': device_id,
                'device_name': device_name,
                'status': display_status,
                'raw_status': raw_status,
                'device_type': attributes.get('type', 'TERMINAL'),
                'manufacturer': attributes.get('manufacturer', 'Square'),
                'has_wifi': has_active_wifi,
                'has_ethernet': has_active_ethernet
            })
        
        return jsonify({'status': 'success', 'terminals': enhanced_devices}), 200
        
    except Exception as e:
        app.logger.error(f"Error in api_get_terminals: {e}")
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/admin/online-orders/<order_id>', methods=['GET', 'OPTIONS'])
@login_required
@role_required(['admin'])
def get_admin_online_order_detail(order_id):
    """Get detailed information for a single online order"""
    if request.method == 'OPTIONS':
        return jsonify({'status': 'ok'}), 200
    
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        # Get the order - using ONLY columns that exist in online_orders
        cursor.execute('''
            SELECT 
                id,
                order_number,
                customer_name,
                customer_email,
                customer_phone,
                shipping_method,
                shipping_address_line1,
                shipping_address_line2,
                shipping_city,
                shipping_state,
                shipping_zip,
                shipping_country,
                shipping_cost,
                subtotal,
                tax,
                total,
                square_checkout_id,
                square_order_id,
                square_payment_id,
                notes,
                created_at,
                notified
            FROM online_orders
            WHERE id = ?
        ''', (order_id,))
        
        order = cursor.fetchone()
        
        if not order:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Order not found'}), 404
        
        # Get order items
        cursor.execute('''
            SELECT 
                id,
                record_id,
                record_title,
                record_artist,
                record_condition,
                price_at_time,
                created_at
            FROM order_items
            WHERE order_id = ?
        ''', (order_id,))
        
        items = cursor.fetchall()
        conn.close()
        
        # Convert order to dict
        order_dict = dict(order)
        
        # Convert items to list of dicts
        items_list = []
        for item in items:
            items_list.append({
                'id': item['id'],
                'record_id': item['record_id'],
                'record_title': item['record_title'],
                'record_artist': item['record_artist'],
                'record_condition': item['record_condition'],
                'price_at_time': float(item['price_at_time']) if item['price_at_time'] else 0,
                'created_at': item['created_at']
            })
        
        return jsonify({
            'status': 'success',
            'order': {
                'id': order_dict['id'],
                'order_number': order_dict['order_number'],
                'customer_name': order_dict['customer_name'] or '—',
                'customer_email': order_dict['customer_email'] or '—',
                'customer_phone': order_dict.get('customer_phone') or '—',
                'shipping_method': order_dict.get('shipping_method') or '—',
                'shipping_address_line1': order_dict.get('shipping_address_line1') or '',
                'shipping_address_line2': order_dict.get('shipping_address_line2') or '',
                'shipping_city': order_dict.get('shipping_city') or '',
                'shipping_state': order_dict.get('shipping_state') or '',
                'shipping_zip': order_dict.get('shipping_zip') or '',
                'shipping_country': order_dict.get('shipping_country') or 'USA',
                'shipping_cost': float(order_dict.get('shipping_cost') or 0),
                'subtotal': float(order_dict.get('subtotal') or 0),
                'tax': float(order_dict.get('tax') or 0),
                'total': float(order_dict.get('total') or 0),
                'square_checkout_id': order_dict.get('square_checkout_id') or '',
                'square_order_id': order_dict.get('square_order_id') or '',
                'square_payment_id': order_dict.get('square_payment_id') or '',
                'notes': order_dict.get('notes') or '',
                'created_at': order_dict.get('created_at'),
                'notified': bool(order_dict.get('notified')) if order_dict.get('notified') is not None else False
            },
            'items': items_list
        })
        
    except Exception as e:
        app.logger.error(f"Error getting online order detail: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/discogs/test-token', methods=['GET'])
@login_required
@role_required(['admin'])
def test_discogs_token():
    """Test if the Discogs token is valid and working."""
    try:
        TOKEN = os.environ.get('DISCOGS_USER_TOKEN')
        if not TOKEN:
            return jsonify({
                'status': 'error',
                'error': 'DISCOGS_USER_TOKEN is not set in environment variables'
            }), 500
        
        # Make a simple test request to Discogs
        headers = {
            'Authorization': f'Discogs token={TOKEN}',
            'User-Agent': 'PigStyleMusic/1.0'
        }
        
        response = requests.get('https://api.discogs.com/oauth/identity', headers=headers, timeout=10)
        
        if response.status_code == 200:
            user_data = response.json()
            return jsonify({
                'status': 'success',
                'message': 'Token is valid',
                'username': user_data.get('username', 'Unknown'),
                'user_id': user_data.get('id', 'Unknown')
            })
        else:
            return jsonify({
                'status': 'error',
                'error': f'Discogs API returned status {response.status_code}',
                'response': response.text[:200] if response.text else 'No response body'
            }), response.status_code
            
    except Exception as e:
        app.logger.error(f"Error testing Discogs token: {str(e)}")
        return jsonify({
            'status': 'error',
            'error': str(e)
        }), 500

@app.route('/api/records/scan-update', methods=['POST'])
def scan_update_record():
    try:
        data = request.json
        barcode = (data.get('barcode') or '').strip()
        location_id = data.get('location_id')
        location_index = data.get('location_index')

        if not barcode:
            return jsonify({'status': 'error', 'error': 'barcode required'}), 400
        if not location_id:
            return jsonify({'status': 'error', 'error': 'location_id required'}), 400
        if location_index is None:
            return jsonify({'status': 'error', 'error': 'location_index required'}), 400

        # statuses that are allowed to be reactivated to active
        SOLD_STATUSES = (3, 4, 5)

        conn = get_db()
        cursor = conn.cursor()
        try:
            cursor.execute("BEGIN IMMEDIATE")

            # --- 1) barcode lookup, NO status filter, indexed ---
            cursor.execute('''
                SELECT r.id, r.artist, r.title, r.barcode,
                       r.location_id, r.last_seen, r.status_id,
                       l.name AS location_name
                FROM records r
                LEFT JOIN locations l ON l.id = r.location_id
                WHERE r.barcode = ?
                LIMIT 1
            ''', (barcode,))
            record = cursor.fetchone()

            # --- 2) fallback: numeric id lookup ---
            if not record and barcode.isdigit():
                cursor.execute('''
                    SELECT r.id, r.artist, r.title, r.barcode,
                           r.location_id, r.last_seen, r.status_id,
                           l.name AS location_name
                    FROM records r
                    LEFT JOIN locations l ON l.id = r.location_id
                    WHERE r.id = ?
                    LIMIT 1
                ''', (int(barcode),))
                record = cursor.fetchone()

            if not record:
                conn.rollback()
                return jsonify({
                    'status': 'error',
                    'error': 'No record found for this barcode'
                }), 404

            current_status = record['status_id']
            reactivated = False

            # --- 3) decide what to do based on current status ---
            if current_status == 2:
                # already active: just move it
                pass
            elif current_status in SOLD_STATUSES:
                # sold -> back to active
                reactivated = True
            else:
                conn.rollback()
                return jsonify({
                    'status': 'error',
                    'error': (
                        f'Record #{record["id"]} is in status {current_status} '
                        f'and cannot be reactivated by scan'
                    ),
                    'record_id': record['id'],
                    'status_id': current_status,
                }), 409

            now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

            if reactivated:
                cursor.execute('''
                    UPDATE records
                    SET status_id = 2,
                        date_sold = NULL,
                        location_id = ?,
                        location_index = ?,
                        last_seen = ?
                    WHERE id = ?
                ''', (location_id, location_index, now, record['id']))
            else:
                cursor.execute('''
                    UPDATE records
                    SET location_id = ?, location_index = ?, last_seen = ?
                    WHERE id = ?
                ''', (location_id, location_index, now, record['id']))

            conn.commit()

            # location name for the response
            if record['location_id'] != location_id:
                cursor.execute('SELECT name FROM locations WHERE id = ?', (location_id,))
                loc = cursor.fetchone()
                location_name = loc['name'] if loc else 'Unknown'
            else:
                location_name = record['location_name'] or 'Unknown'

            return jsonify({
                'status': 'success',
                'reactivated': reactivated,
                'previous_status_id': current_status,
                'record': {
                    'id': record['id'],
                    'artist': record['artist'],
                    'title': record['title'],
                    'barcode': record['barcode'],
                    'location_id': location_id,
                    'location_name': location_name,
                    'location_index': location_index,
                    'last_seen': now,
                    'status_id': 2,
                }
            })

        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    except Exception as e:
        app.logger.error(f"Scan update error: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500




@app.route('/api/admin/online-orders', methods=['GET', 'OPTIONS'])
def get_admin_online_orders():
    """Get all orders from online_orders table for admin panel"""
    if request.method == 'OPTIONS':
        return jsonify({'status': 'ok'}), 200
    
    try:
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 20, type=int)
        search = request.args.get('search', '').strip()
        
        offset = (page - 1) * per_page
        
        conn = get_db()
        cursor = conn.cursor()
        
        query = '''
            SELECT 
                id,
                order_number,
                customer_name,
                customer_email,
                customer_phone,
                shipping_method,
                shipping_address_line1,
                shipping_address_line2,
                shipping_city,
                shipping_state,
                shipping_zip,
                shipping_country,
                shipping_cost,
                subtotal,
                tax,
                total,
                square_checkout_id,
                square_order_id,
                square_payment_id,
                notes,
                created_at,
                notified
            FROM online_orders
            WHERE 1=1
        '''
        params = []
        
        if search:
            query += ''' AND (
                order_number LIKE ? OR 
                customer_name LIKE ? OR 
                customer_email LIKE ?
            )'''
            search_term = f'%{search}%'
            params.extend([search_term, search_term, search_term])
        
        query += ' ORDER BY created_at DESC LIMIT ? OFFSET ?'
        params.extend([per_page, offset])
        
        cursor.execute(query, params)
        orders = cursor.fetchall()
        
        # Get total count separately
        count_query = 'SELECT COUNT(*) as total FROM online_orders WHERE 1=1'
        count_params = []
        if search:
            count_query += ''' AND (
                order_number LIKE ? OR 
                customer_name LIKE ? OR 
                customer_email LIKE ?
            )'''
            count_params.extend([search_term, search_term, search_term])
        
        cursor.execute(count_query, count_params)
        total = cursor.fetchone()['total']
        
        conn.close()
        
        orders_list = []
        for order in orders:
            order_dict = dict(order)
            # Get item count for each order
            conn2 = get_db()
            cur2 = conn2.cursor()
            cur2.execute('SELECT COUNT(*) as item_count FROM order_items WHERE order_id = ?', (order_dict['id'],))
            item_count = cur2.fetchone()['item_count']
            conn2.close()
            order_dict['item_count'] = item_count
            orders_list.append(order_dict)
        
        return jsonify({
            'status': 'success',
            'orders': orders_list,
            'total': total,
            'page': page,
            'per_page': per_page,
            'total_pages': (total + per_page - 1) // per_page if total > 0 else 1
        })
        
    except Exception as e:
        app.logger.error(f"Error getting admin online orders: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/online-checkout', methods=['POST'])
def process_online_checkout():
    """
    Create a Square payment link for online store checkout.
    Writes to online_orders table.
    Used by: Shop page cart checkout.
    """
    try:
        data = request.json
        items = data.get('items', [])
        item_type = data.get('item_type', 'record')
        shipping = data.get('shipping')
        subtotal = data.get('subtotal', 0)
        total = data.get('total', 0)

        order_id = str(uuid.uuid4())
        date_str = datetime.now().strftime('%Y%m%d')
        random_chars = ''.join(random.choices(string.ascii_uppercase + string.digits, k=4))
        order_number = f"PS-{date_str}-{random_chars}"

        if not items or total <= 0:
            return jsonify({'status': 'error', 'error': 'Invalid cart data'}), 400

        access_token = os.environ.get('SQUARE_ACCESS_TOKEN')
        location_id = os.environ.get('SQUARE_LOCATION_ID')

        if not access_token or not location_id:
            return jsonify({'status': 'error', 'error': 'Payment system not configured'}), 500

        # ===== BUILD SQUARE LINE ITEMS =====
        line_items = []
        item_ids = []
        record_descriptions = []

        def trim_string(s, max_length=50):
            if not s:
                return ''
            s = str(s)
            if len(s) <= max_length:
                return s
            return s[:max_length - 3] + '...'

        for item in items:
            if item_type == 'accessory':
                item_name = item.get('description') or item.get('title', 'Merchandise')
                barcode = item.get('bar_code') or 'NO-BARCODE'
                trimmed_name = trim_string(item_name)
                record_descriptions.append(f"{barcode} | ACC: {trimmed_name}")
                display_name = item_name
            else:
                barcode = item.get('barcode') or item.get('bar_code') or 'NO-BARCODE'
                artist = item.get('artist', 'Unknown Artist')
                title = item.get('title', 'Unknown Title')
                trimmed_artist = trim_string(artist)
                trimmed_title = trim_string(title)
                record_descriptions.append(f"{barcode} | {trimmed_artist} | {trimmed_title}")
                artist_name = item.get('artist', '')
                item_name = item.get('title', 'Unknown')
                if artist_name:
                    display_name = f"{artist_name} - {item_name}"
                else:
                    display_name = item_name

            line_items.append({
                "name": display_name,
                "quantity": str(item.get('quantity', 1)),
                "base_price_money": {"amount": int(round(float(item.get('price', 0)) * 100)), "currency": "USD"}
            })

            item_id = item.get('copy_id') or item.get('accessory_id') or item.get('id')
            if item_id:
                item_ids.append(str(item_id))

        if shipping and shipping.get('amount', 0) > 0:
            line_items.append({
                "name": "Shipping",
                "quantity": "1",
                "base_price_money": {"amount": int(round(shipping.get('amount', 0) * 100)), "currency": "USD"}
            })

        tax_amount = data.get('tax', 0)
        if tax_amount and float(tax_amount) > 0:
            line_items.append({
                "name": "Sales Tax",
                "quantity": "1",
                "base_price_money": {"amount": int(round(float(tax_amount) * 100)), "currency": "USD"}
            })

        formatted_note = " || ".join(record_descriptions)
        if len(formatted_note) > 500:
            formatted_note = formatted_note[:497] + "..."

        metadata = {
            'order_id': str(order_id),
            'order_number': order_number,
            'item_type': item_type,
            'item_ids': json.dumps(item_ids),
            'customer_name': data.get('customer_name', 'Walk-in Customer'),
            'customer_email': data.get('customer_email', ''),
            'customer_phone': data.get('customer_phone', ''),
            'shipping_method': shipping.get('method', 'pickup') if shipping else 'pickup',
            'address': data.get('address', ''),
            'city': data.get('city', ''),
            'state': data.get('state', ''),
            'zip': data.get('zip', ''),
            'notes': data.get('notes', '')
        }

        headers = {
            'Authorization': f'Bearer {access_token}',
            'Content-Type': 'application/json',
            'Square-Version': '2026-01-22'
        }

        # ===== DETECT ENVIRONMENT FROM REQUEST =====
        referer = request.headers.get('Referer', '')
        origin = request.headers.get('Origin', '')
        host = request.headers.get('Host', '')

        if 'localhost' in referer or 'localhost' in origin or 'localhost' in host:
            if ':8000' in referer or ':8000' in origin:
                redirect_url = f"http://localhost:8000/?page=cart&status=completed&order_id={order_id}"
            else:
                redirect_url = f"http://localhost:8000/?page=cart&status=completed&order_id={order_id}"
        else:
            redirect_url = f"https://www.pigstylemusic.com/?page=cart&status=completed&order_id={order_id}"

        app.logger.info(f"🔀 Redirect URL: {redirect_url}")

        # ===== CREATE SQUARE PAYMENT LINK =====
        payload = {
            "idempotency_key": str(uuid.uuid4()),
            "order": {
                "location_id": location_id,
                "line_items": line_items,
                "reference_id": str(order_id)
            },
            "payment_note": formatted_note,
            "metadata": metadata,
            "checkout_options": {"redirect_url": redirect_url}
        }

        square_base_url = 'https://connect.squareup.com'
        response = requests.post(
            f'{square_base_url}/v2/online-checkout/payment-links',
            headers=headers,
            json=payload
        )

        if response.status_code != 200:
            app.logger.error(f"Square error: {response.status_code} - {response.text}")
            return jsonify({'status': 'error', 'error': 'Failed to create payment link'}), 400

        result = response.json()
        payment_link = result.get('payment_link', {})
        checkout_url = payment_link.get('url')
        square_order_id = payment_link.get('order_id')

        if not square_order_id or not checkout_url:
            return jsonify({'status': 'error', 'error': 'Missing required data from Square'}), 500

        # ===== SAVE TO online_orders TABLE =====
        shipping_method = shipping.get('method', 'pickup') if shipping else 'pickup'
        shipping_cost = float(shipping.get('amount', 0)) if shipping else 0

        conn = get_db()
        cursor = conn.cursor()

        try:
            cursor.execute("BEGIN TRANSACTION")

            cursor.execute('''
                INSERT INTO online_orders (
                    id,
                    order_number,
                    customer_name,
                    customer_email,
                    customer_phone,
                    shipping_method,
                    shipping_address_line1,
                    shipping_address_line2,
                    shipping_city,
                    shipping_state,
                    shipping_zip,
                    shipping_country,
                    shipping_cost,
                    subtotal,
                    tax,
                    total,
                    square_checkout_id,
                    square_order_id,
                    square_payment_id,
                    notes,
                    created_at,
                    notified
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, 0)
            ''', (
                order_id,
                order_number,
                data.get('customer_name', 'Walk-in Customer'),
                data.get('customer_email', ''),
                data.get('customer_phone', ''),
                shipping_method,
                data.get('address', ''),
                data.get('apt', ''),
                data.get('city', ''),
                data.get('state', ''),
                data.get('zip', ''),
                data.get('country', 'USA'),
                shipping_cost,
                subtotal,
                data.get('tax', 0),
                total,
                payment_link.get('id'),
                square_order_id,
                '',
                data.get('notes', '')
            ))

            for item in items:
                cursor.execute('''
                    INSERT INTO order_items (
                        order_id,
                        record_id,
                        record_title,
                        record_artist,
                        record_condition,
                        price_at_time,
                        created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ''', (
                    order_id,
                    item.get('copy_id'),
                    item.get('title'),
                    item.get('artist'),
                    item.get('condition'),
                    float(item.get('price'))
                ))

            conn.commit()
            app.logger.info(f"✅ Online order {order_id} ({order_number}) saved to online_orders table")

        except Exception as e:
            conn.rollback()
            app.logger.error(f"❌ Error creating online order: {str(e)}")
            app.logger.error(traceback.format_exc())
            conn.close()
            return jsonify({
                'status': 'error',
                'error': f'Order could not be saved: {str(e)}'
            }), 500

        finally:
            try:
                conn.close()
            except Exception:
                pass

        return jsonify({
            'status': 'success',
            'checkout_url': checkout_url,
            'order_id': order_id,
            'order_number': order_number,
            'square_order_id': square_order_id
        }), 200

    except Exception as e:
        app.logger.error(f"Online checkout error: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': f'Server error: {str(e)}'}), 500

@app.route('/api/square/terminal/checkout', methods=['POST'])
@login_required
@role_required(['admin'])
def api_create_terminal_checkout():
    """Create a new terminal checkout"""
    try:
        data = request.get_json()
        if not data:
            return jsonify({'status': 'error', 'message': 'No data provided'}), 400
            
        # Log the full request for debugging
        app.logger.info("=" * 60)
        app.logger.info("📟 POS CHECKOUT REQUEST RECEIVED")
        app.logger.info(f"Raw data: {data}")
        
        amount_cents = data.get('amount_cents')
        record_ids = data.get('record_ids', [])
        record_titles = data.get('record_titles', [])
        reference_id = data.get('reference_id')
        device_id = data.get('device_id')
        
        # Check each required field individually
        missing_fields = []
        
        if amount_cents is None:
            missing_fields.append('amount_cents')
        elif not isinstance(amount_cents, (int, float)) or amount_cents <= 0:
            app.logger.error(f"Invalid amount_cents: {amount_cents}")
            return jsonify({'status': 'error', 'message': f'amount_cents must be a positive number, got {amount_cents}'}), 400
            
        if not record_ids:
            missing_fields.append('record_ids')
        elif not isinstance(record_ids, list):
            app.logger.error(f"record_ids is not a list: {record_ids}")
            return jsonify({'status': 'error', 'message': 'record_ids must be an array'}), 400
            
        if not record_titles:
            missing_fields.append('record_titles')
        elif not isinstance(record_titles, list):
            app.logger.error(f"record_titles is not a list: {record_titles}")
            return jsonify({'status': 'error', 'message': 'record_titles must be an array'}), 400
            
        if not device_id:
            missing_fields.append('device_id')
        elif not isinstance(device_id, str) or not device_id.strip():
            app.logger.error(f"Invalid device_id: {device_id}")
            return jsonify({'status': 'error', 'message': 'device_id must be a non-empty string'}), 400
        
        if missing_fields:
            app.logger.error(f"Missing fields: {missing_fields}")
            return jsonify({
                'status': 'error', 
                'message': f'Missing required fields: {", ".join(missing_fields)}',
                'missing_fields': missing_fields
            }), 400
        
        # Clean device_id
        original_device_id = device_id
        device_id = str(device_id).strip()
        if device_id.startswith('device:'):
            device_id = device_id[len('device:'):]
        
        app.logger.info(f"✅ All fields present:")
        app.logger.info(f"  amount_cents: {amount_cents}")
        app.logger.info(f"  record_ids: {record_ids}")
        app.logger.info(f"  record_titles: {record_titles}")
        app.logger.info(f"  reference_id: {reference_id}")
        app.logger.info(f"  device_id (original): {original_device_id}")
        app.logger.info(f"  device_id (cleaned): {device_id}")
        
        result, error = create_square_terminal_checkout(
            amount_cents, 
            record_ids, 
            record_titles, 
            reference_id, 
            device_id
        )
        
        if error:
            app.logger.error(f"Square checkout error: {error}")
            return jsonify({'status': 'error', 'message': error}), 400
        
        app.logger.info("✅ POS checkout successful")
        return jsonify({'status': 'success', 'checkout': result.get('checkout', {})}), 200
        
    except Exception as e:
        app.logger.error(f"Error in api_create_terminal_checkout: {e}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'message': str(e)}), 500


@app.route('/api/square/terminal/checkout/<checkout_id>/status', methods=['GET'])
@login_required
@role_required(['admin'])
def api_get_checkout_status(checkout_id):
    """Get status of a terminal checkout"""
    try:
        result, error = get_terminal_checkout_status(checkout_id)
        
        if error:
            return jsonify({'status': 'error', 'message': error}), 400
        
        return jsonify({'status': 'success', 'checkout': result}), 200
        
    except Exception as e:
        app.logger.error(f"Error in api_get_checkout_status: {e}")
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/aent/price', methods=['GET'])
def aent_price():
    """Look up AENT retail and wholesale prices.

    Accepted query parameters (checked in this order):
      upc     - barcode digits only
      catno   - catalog number, case-insensitive, trimmed
      artist  - artist name  (requires title)
      title   - title        (requires artist)

    Returns the raw rows. The frontend decides match order.
    """

    upc = ''.join(
        ch for ch in request.args.get('upc', '') if ch.isdigit()
    )
    catno = request.args.get('catno', '').strip()
    artist = request.args.get('artist', '').strip()
    title = request.args.get('title', '').strip()

    if not upc and not catno and not (artist and title):
        return jsonify({
            'status': 'error',
            'error': 'Provide a UPC, catalog number, or artist + title'
        }), 400

    if not os.path.exists(AENT_INDEX_FILE):
        return jsonify({
            'status': 'error',
            'error': 'AENT catalog index is not available'
        }), 409

    conn = None
    try:
        conn = sqlite3.connect(
            f'file:{AENT_INDEX_FILE}?mode=ro',
            uri=True,
            timeout=10
        )
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()

        if upc:
            app.logger.info(f"AENT price lookup: upc={upc!r}")
            cur.execute("""
                SELECT catno, artist, title, upc, wholesale, retail
                FROM aent
                WHERE upc = ?
                LIMIT 10
            """, (upc,))

        elif catno:
            app.logger.info(f"AENT price lookup: catno={catno!r}")
            cur.execute("""
                SELECT catno, artist, title, upc, wholesale, retail
                FROM aent
                WHERE LOWER(TRIM(catno)) = LOWER(TRIM(?))
                LIMIT 10
            """, (catno,))

        else:
            # Extract the first token of the artist name for loose comparison.
            # "Neil Young"     -> "Neil"
            # "Waylon*"        -> "Waylon"
            # "Elvis*"         -> "Elvis"
            # "John Lennon & Yoko Ono" -> "John"
            # Used in the LIKE check because AENT stores artists as
            # "LAST,FIRST" while Discogs gives "First Last".
            first_token = ''
            for tok in artist.replace('*', ' ').replace(',', ' ').split():
                first_token = tok
                break

            app.logger.info(
                f"AENT price lookup: artist={artist!r} title={title!r} "
                f"first_token={first_token!r}"
            )

            cur.execute("""
                SELECT catno, artist, title, upc, wholesale, retail
                FROM aent
                WHERE LOWER(TRIM(title)) = LOWER(TRIM(?))
                  AND (
                    LOWER(TRIM(artist)) = LOWER(TRIM(?))
                    OR LOWER(artist) LIKE '%' || LOWER(?) || '%'
                  )
                LIMIT 10
            """, (title, artist, first_token))

        results = [dict(row) for row in cur.fetchall()]

        if results:
            app.logger.info(
                f"AENT price lookup: {len(results)} match(es) "
                f"for upc={upc!r} catno={catno!r} "
                f"artist={artist!r} title={title!r}"
            )
        else:
            app.logger.warning(
                f"AENT price lookup: NO MATCH for upc={upc!r} catno={catno!r} "
                f"artist={artist!r} title={title!r}"
            )

        return jsonify({
            'status': 'success',
            'results': results
        })

    except Exception as e:
        app.logger.error(f'AENT price lookup error: {e}')
        app.logger.error(traceback.format_exc())
        return jsonify({
            'status': 'error',
            'error': str(e)
        }), 500

    finally:
        if conn is not None:
            conn.close()



@app.route('/api/print/ql800', methods=['POST'])
def print_ql800():
    # Expect multipart/form-data with a 'label' file (PNG)
    if 'label' not in request.files:
        return jsonify({'status': 'error', 'error': 'No label file provided'}), 400

    file = request.files['label']
    if not file:
        return jsonify({'status': 'error', 'error': 'Empty file'}), 400

    # Optional: copies, page size override
    copies = request.form.get('copies', '1')
    page_size = request.form.get('page_size', '38X1')

    # Save to a temp file
    tmp_dir = tempfile.gettempdir()
    tmp_path = os.path.join(tmp_dir, f'ql800_{uuid.uuid4().hex}.png')
    file.save(tmp_path)

    try:
        cmd = [
            'lp', '-d', 'QL800',
            '-o', f'PageSize={page_size}',
            '-n', str(copies),
            tmp_path
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if result.returncode != 0:
            return jsonify({
                'status': 'error',
                'error': result.stderr.strip() or 'lp failed',
                'stdout': result.stdout.strip()
            }), 500

        return jsonify({
            'status': 'success',
            'job': result.stdout.strip()
        })
    except subprocess.TimeoutExpired:
        return jsonify({'status': 'error', 'error': 'lp timed out'}), 504
    except Exception as e:
        return jsonify({'status': 'error', 'error': str(e)}), 500
    finally:
        try:
            os.remove(tmp_path)
        except OSError:
            pass

@app.route('/api/square/terminal/checkout/<checkout_id>/cancel', methods=['POST'])
@login_required
@role_required(['admin'])
def api_cancel_checkout(checkout_id):
    """Cancel a pending terminal checkout"""
    try:
        result, error = cancel_terminal_checkout(checkout_id)
        
        if error:
            return jsonify({'status': 'error', 'message': error}), 400
        
        return jsonify({'status': 'success', 'result': result}), 200
        
    except Exception as e:
        app.logger.error(f"Error in api_cancel_checkout: {e}")
        return jsonify({'status': 'error', 'message': str(e)}), 500



# ==================== AUTHENTICATION ENDPOINTS ====================

@app.route('/api/login2', methods=['POST', 'OPTIONS'])
def login2():
    """Test login endpoint - simplified version"""
    if request.method == 'OPTIONS':
        response = jsonify({'status': 'ok'})
        response.headers.add('Access-Control-Allow-Origin', 'http://localhost:8000')
        response.headers.add('Access-Control-Allow-Headers', 'Content-Type,Authorization')
        response.headers.add('Access-Control-Allow-Methods', 'GET,POST,PUT,DELETE,OPTIONS')
        response.headers.add('Access-Control-Allow-Credentials', 'true')
        return response, 200
    
    try:
        data = request.get_json(force=True, silent=True)
        
        if data is None:
            return jsonify({'status': 'error', 'error': 'Invalid JSON data'}), 400

        required_fields = ['username', 'password']
        for field in required_fields:
            if field not in data:
                return jsonify({'status': 'error', 'error': f'{field} required'}), 400

        username = data['username']
        password = data['password']

        conn = get_db()
        cursor = conn.cursor()

        cursor.execute('SELECT id, username, email, password_hash, role, full_name, store_credit_balance FROM users WHERE username = ?', (username,))
        user = cursor.fetchone()
        
        if not user:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Invalid username or password'}), 401

        stored_hash = user['password_hash']
        
        if '$' in stored_hash:
            salt, hash_value = stored_hash.split('$')
            password_hash = hashlib.sha256((salt + password).encode()).hexdigest()
            
            if password_hash != hash_value:
                conn.close()
                return jsonify({'status': 'error', 'error': 'Invalid username or password'}), 401
        else:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Invalid password format'}), 401

        cursor.execute('UPDATE users SET last_login = CURRENT_TIMESTAMP WHERE id = ?', (user['id'],))
        conn.commit()
        conn.close()

        session['user_id'] = user['id']
        session['username'] = user['username']
        session['role'] = user['role']
        session['logged_in'] = True
        
        user_data = {
            'id': user['id'],
            'username': user['username'],
            'email': user['email'],
            'role': user['role'],
            'full_name': user['full_name'],
            'store_credit_balance': float(user['store_credit_balance']) if user['store_credit_balance'] is not None else 0.0
        }
        
        response = jsonify({'status': 'success', 'message': 'Login successful', 'user': user_data})
        response.headers.add('Access-Control-Allow-Origin', 'http://localhost:8000')
        response.headers.add('Access-Control-Allow-Credentials', 'true')
        return response

    except Exception as e:
        app.logger.error(f"Login2 error: {str(e)}")
        response = jsonify({'status': 'error', 'error': f'Server error: {str(e)}'})
        response.headers.add('Access-Control-Allow-Origin', 'http://localhost:8000')
        response.headers.add('Access-Control-Allow-Credentials', 'true')
        return response, 500
 

@app.route('/api/login', methods=['POST', 'OPTIONS'])
def login():
    """Authenticate user and return user data with session"""
    if request.method == 'OPTIONS':
        response = jsonify({'status': 'ok'})
        response.headers.add('Access-Control-Allow-Origin', 'http://localhost:8000')
        response.headers.add('Access-Control-Allow-Headers', 'Content-Type,Authorization')
        response.headers.add('Access-Control-Allow-Methods', 'GET,POST,PUT,DELETE,OPTIONS')
        response.headers.add('Access-Control-Allow-Credentials', 'true')
        return response, 200
    
    try:
        data = request.get_json(force=True, silent=True)
        
        if data is None:
            return jsonify({'status': 'error', 'error': 'Invalid JSON data'}), 400

        required_fields = ['username', 'password']
        for field in required_fields:
            if field not in data:
                return jsonify({'status': 'error', 'error': f'{field} required'}), 400

        username = data['username']
        password = data['password']

        conn = get_db()
        cursor = conn.cursor()

        cursor.execute('SELECT id, username, email, password_hash, role, full_name, store_credit_balance FROM users WHERE username = ?', (username,))
        user = cursor.fetchone()
        
        if not user:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Invalid username or password'}), 401

        stored_hash = user['password_hash']
        
        if '$' in stored_hash:
            salt, hash_value = stored_hash.split('$')
            password_hash = hashlib.sha256((salt + password).encode()).hexdigest()
            
            if password_hash != hash_value:
                conn.close()
                return jsonify({'status': 'error', 'error': 'Invalid username or password'}), 401
        else:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Invalid password format'}), 401

        cursor.execute('UPDATE users SET last_login = CURRENT_TIMESTAMP WHERE id = ?', (user['id'],))
        conn.commit()
        conn.close()

        session['user_id'] = user['id']
        session['username'] = user['username']
        session['role'] = user['role']
        session['logged_in'] = True
        
        user_data = {
            'id': user['id'],
            'username': user['username'],
            'email': user['email'],
            'role': user['role'],
            'full_name': user['full_name'],
            'store_credit_balance': float(user['store_credit_balance']) if user['store_credit_balance'] is not None else 0.0
        }
        
        response = jsonify({'status': 'success', 'message': 'Login successful', 'user': user_data})
        response.headers.add('Access-Control-Allow-Origin', 'http://localhost:8000')
        response.headers.add('Access-Control-Allow-Credentials', 'true')
        return response

    except Exception as e:
        app.logger.error(f"Login error: {str(e)}")
        response = jsonify({'status': 'error', 'error': f'Server error: {str(e)}'})
        response.headers.add('Access-Control-Allow-Origin', 'http://localhost:8000')
        response.headers.add('Access-Control-Allow-Credentials', 'true')
        return response, 500


@app.route('/logout', methods=['POST'])
def logout():
    """Log out the current user"""
    session.clear()
    response = jsonify({'status': 'success', 'message': 'Logged out successfully'})
    response.set_cookie('session', '', expires=0, max_age=0, path='/', httponly=True, samesite='Lax')
    return response


@app.route('/session/check', methods=['GET'])
def check_session():
    """Check if user is logged in and return session info"""
    if 'user_id' in session and session.get('logged_in'):
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('SELECT id, username, email, role, full_name, store_credit_balance FROM users WHERE id = ?', (session['user_id'],))
        user = cursor.fetchone()
        conn.close()
        
        if user:
            return jsonify({
                'status': 'success',
                'logged_in': True,
                'user': {
                    'id': user['id'],
                    'username': user['username'],
                    'email': user['email'],
                    'role': user['role'],
                    'full_name': user['full_name'],
                    'store_credit_balance': float(user['store_credit_balance']) if user['store_credit_balance'] is not None else 0.0
                }
            })
    
    return jsonify({'status': 'success', 'logged_in': False, 'user': None})


# ==================== YOUTUBE ENDPOINTS ====================

@app.route('/api/youtube/status', methods=['GET'])
def youtube_status():
    """Check if YouTube API is configured"""
    youtube_api_key = os.environ.get('YOUTUBE_API_KEY')
    return jsonify({'status': 'success', 'configured': bool(youtube_api_key)})


@app.route('/api/youtube/search', methods=['POST'])
def youtube_search():
    """Proxy YouTube API search"""
    try:
        data = request.get_json()
        query = data.get('query')
        
        if not query:
            return jsonify({'status': 'error', 'error': 'Search query required'}), 400
        
        youtube_api_key = os.environ.get('YOUTUBE_API_KEY')
        if not youtube_api_key:
            return jsonify({'status': 'error', 'error': 'YouTube API not configured'}), 503
        
        search_url = "https://www.googleapis.com/youtube/v3/search"
        params = {
            'part': 'snippet',
            'q': query,
            'type': 'video',
            'maxResults': 20,
            'videoEmbeddable': 'true',
            'videoDuration': 'short',
            'order': 'relevance',
            'key': youtube_api_key
        }
        
        response = requests.get(search_url, params=params)
        
        if response.status_code != 200:
            return jsonify({'status': 'error', 'error': f'YouTube API error: {response.status_code}'}), response.status_code
        
        data = response.json()
        results = []
        
        for item in data.get('items', []):
            video_id = item.get('id', {}).get('videoId')
            if not video_id:
                continue
            snippet = item.get('snippet', {})
            results.append({
                'title': snippet.get('title', ''),
                'channel': snippet.get('channelTitle', ''),
                'url': f"https://www.youtube.com/watch?v={video_id}",
                'video_id': video_id,
                'thumbnail': snippet.get('thumbnails', {}).get('default', {}).get('url', '')
            })
        
        return jsonify({'status': 'success', 'results': results})
        
    except Exception as e:
        app.logger.error(f"YouTube search error: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


# ==================== USER MANAGEMENT ENDPOINTS ====================

@app.route('/users', methods=['POST'])
@role_required(['admin'])
def create_user():
    data = request.get_json()
    if not data:
        return jsonify({'status': 'error', 'error': 'No data provided'}), 400

    if 'username' not in data or 'role' not in data:
        return jsonify({'status': 'error', 'error': 'username and role required'}), 400

    username = data['username']
    role = data['role']
    
    if role not in ['admin', 'consignor', 'youtube_linker', 'seller']:
        return jsonify({'status': 'error', 'error': 'Invalid role'}), 400

    conn = get_db()
    cursor = conn.cursor()

    cursor.execute('SELECT id FROM users WHERE username = ?', (username,))
    if cursor.fetchone():
        conn.close()
        return jsonify({'status': 'error', 'error': 'Username already exists'}), 400

    full_name = data.get('full_name', '')
    initials = data.get('initials', '')
    flag_color = data.get('flag_color', '')
    email = data.get('email', '')
    password = data.get('password', '')

    if role != 'seller' and not password:
        conn.close()
        return jsonify({'status': 'error', 'error': 'Password required for this role'}), 400

    if password:
        salt = secrets.token_hex(16)
        password_hash = f"{salt}${hashlib.sha256((salt + password).encode()).hexdigest()}"
    else:
        password_hash = None

    cursor.execute('''
        INSERT INTO users (username, email, password_hash, role, full_name, initials, flag_color, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
    ''', (username, email if email else None, password_hash, role, full_name, initials, flag_color if flag_color else None))

    user_id = cursor.lastrowid
    conn.commit()
    conn.close()

    return jsonify({'status': 'success', 'message': 'User created successfully', 'user_id': user_id})

@app.route('/users', methods=['GET'])
@role_required(['admin'])
def get_users():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT id, username, email, role, full_name, phone, address, created_at, last_login, store_credit_balance, initials, is_active FROM users ORDER BY username')
    users = cursor.fetchall()
    conn.close()

    users_list = []
    for user in users:
        users_list.append({
            'id': user['id'],
            'username': user['username'],
            'email': user['email'],
            'role': user['role'],
            'full_name': user['full_name'],
            'phone': user['phone'],
            'address': user['address'],
            'created_at': user['created_at'],
            'last_login': user['last_login'],
            'store_credit_balance': float(user['store_credit_balance']) if user['store_credit_balance'] is not None else 0.0,
            'initials': user['initials'],
            'is_active': bool(user['is_active']) if user['is_active'] is not None else True
        })

    return jsonify({'status': 'success', 'count': len(users_list), 'users': users_list})

@app.route('/users/<int:user_id>', methods=['GET'])
@role_required(['admin'])
def get_user(user_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT id, username, email, full_name, phone, address, role, created_at, last_login, store_credit_balance, initials, is_active FROM users WHERE id = ?', (user_id,))
    user = cursor.fetchone()
    conn.close()

    if user:
        return jsonify({
            'id': user['id'],
            'username': user['username'],
            'email': user['email'],
            'full_name': user['full_name'],
            'phone': user['phone'],
            'address': user['address'],
            'role': user['role'],
            'created_at': user['created_at'],
            'last_login': user['last_login'],
            'store_credit_balance': float(user['store_credit_balance']) if user['store_credit_balance'] is not None else 0.0,
            'initials': user['initials'],
            'is_active': bool(user['is_active']) if user['is_active'] is not None else True
        })
    else:
        return jsonify({'error': 'User not found'}), 404

@app.route('/users/<int:user_id>', methods=['PUT'])
@role_required(['admin'])
def update_user(user_id):
    data = request.get_json()
    if not data:
        return jsonify({'status': 'error', 'error': 'No data provided'}), 400

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT id FROM users WHERE id = ?', (user_id,))
    if not cursor.fetchone():
        conn.close()
        return jsonify({'status': 'error', 'error': 'User not found'}), 404

    allowed_fields = ['store_credit_balance', 'full_name', 'phone', 'address', 'payout_requested']
    update_fields = []
    update_values = []

    for key, value in data.items():
        if key in allowed_fields:
            update_fields.append(f"{key} = ?")
            update_values.append(value)

    if not update_fields:
        conn.close()
        return jsonify({'status': 'error', 'error': 'No valid fields to update'}), 400

    update_values.append(user_id)
    cursor.execute(f"UPDATE users SET {', '.join(update_fields)} WHERE id = ?", update_values)
    conn.commit()
    conn.close()

    return jsonify({'status': 'success', 'message': 'User updated'})

@app.route('/users/<int:user_id>/reset-password', methods=['POST'])
@role_required(['admin'])
def reset_password(user_id):
    data = request.get_json()
    if not data or 'new_password' not in data:
        return jsonify({'status': 'error', 'error': 'new_password required'}), 400

    new_password = data['new_password']
    conn = get_db()
    cursor = conn.cursor()
    salt = secrets.token_hex(16)
    password_hash = f"{salt}${hashlib.sha256((salt + new_password).encode()).hexdigest()}"
    cursor.execute('UPDATE users SET password_hash = ? WHERE id = ?', (password_hash, user_id))
    conn.commit()
    conn.close()

    return jsonify({'status': 'success', 'message': 'Password reset successfully'})

@app.route('/users/<int:user_id>', methods=['DELETE'])
@role_required(['admin'])
def delete_user(user_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT id, username FROM users WHERE id = ?', (user_id,))
    user = cursor.fetchone()
    
    if not user:
        conn.close()
        return jsonify({'status': 'error', 'error': 'User not found'}), 404
    
    cursor.execute('SELECT COUNT(*) as count FROM records WHERE consignor_id = ?', (user_id,))
    records_count = cursor.fetchone()['count']
    
    if records_count > 0:
        conn.close()
        return jsonify({'status': 'error', 'error': f'Cannot delete user with {records_count} existing records'}), 400
    
    cursor.execute('DELETE FROM users WHERE id = ?', (user_id,))
    conn.commit()
    conn.close()
    
    return jsonify({'status': 'success', 'message': f'User {user["username"]} deleted successfully'})

# ==================== GENRE-RELATED ENDPOINTS REMOVED ====================
# The following endpoints have been removed:
# - GET /artist-genre
# - GET /artist-genre/<artist_name>
# - POST /artist-genre
# - PUT /artist-genre/<artist_name>
# - GET /artist-genre/genre/<int:genre_id>
# - GET /genres
# - POST /genres
# - GET /genres/by-name/<genre_name>
# - GET /artists/with-genres (modified below to return artists without genre)

# ==================== ARTISTS ENDPOINT (MODIFIED - NO GENRES) ====================

@app.route('/artists', methods=['GET'])
def get_artists():
    """Get all unique artists from records (no genre mapping)"""
    search_term = request.args.get('search', '')
    conn = get_db()
    cursor = conn.cursor()
    if search_term:
        cursor.execute('SELECT DISTINCT artist FROM records WHERE artist LIKE ? ORDER BY artist', (f'%{search_term}%',))
    else:
        cursor.execute('SELECT DISTINCT artist FROM records ORDER BY artist')
    artists = cursor.fetchall()
    conn.close()
    return jsonify({'status': 'success', 'artists': [dict(artist) for artist in artists]})

@app.route('/records', methods=['POST'])
def create_record():
    data = request.get_json()
    if not data:
        return jsonify({'status': 'error', 'error': 'No data provided'}), 400

    # ✅ price is optional — removed from required_fields
    required_fields = ['artist', 'title', 'batch_id']
    for field in required_fields:
        if field not in data or data[field] is None:
            return jsonify({'status': 'error', 'error': f'{field} is required'}), 400

    batch_id = data.get('batch_id')
    if not batch_id:
        return jsonify({'status': 'error', 'error': 'batch_id must be a valid draft ID'}), 400

    conn = get_db()
    cursor = conn.cursor()

    try:
        consignor_id = data.get('consignor_id')
        commission_rate = data.get('commission_rate')
        status_id = data.get('status_id', 1)

        # ✅ price is optional — null/empty stays null, otherwise coerce to float
        raw_price = data.get('store_price')
        store_price = None if raw_price in (None, '') else float(raw_price)

        condition_sleeve_id = data.get('condition_sleeve_id')
        condition_disc_id = data.get('condition_disc_id')

        if not condition_sleeve_id and data.get('condition'):
            cursor.execute('SELECT id FROM d_condition WHERE condition_name = ?', (data.get('condition'),))
            result = cursor.fetchone()
            if result:
                condition_sleeve_id = result['id']
                condition_disc_id = result['id']

        discogs_genre_raw = data.get('discogs_genre_raw', '')
        notes = data.get('notes', '')

        # Location fields - only location_id and location_index
        location_id = data.get('location_id')
        location_index = data.get('location_index')
        format_id = data.get('format_id')

        # ===== Discogs release ID =====
        discogs_release_id = data.get('discogs_release_id')

        # ===== GET last_seen from request or use CURRENT_TIMESTAMP =====
        last_seen = data.get('last_seen')
        if last_seen:
            last_seen_value = last_seen
        else:
            last_seen_value = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        cursor.execute('''
            INSERT INTO records (
                artist, title, barcode, image_url, catalog_number,
                condition_sleeve_id, condition_disc_id, store_price,
                consignor_id, commission_rate, status_id, discogs_genre_raw, notes,
                batch_id, format_id, location_id, location_index,
                discogs_release_id,
                created_at, last_seen
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, ?)
        ''', (
            data.get('artist'),
            data.get('title'),
            data.get('barcode', ''),
            data.get('image_url', ''),
            data.get('catalog_number', ''),
            condition_sleeve_id,
            condition_disc_id,
            store_price,                      # ✅ was: float(data.get('store_price', 0.0))
            consignor_id,
            float(commission_rate) if commission_rate else None,
            int(status_id),
            discogs_genre_raw,
            notes,
            batch_id,
            format_id,
            location_id,
            location_index,
            discogs_release_id,
            last_seen_value
        ))

        record_id = cursor.lastrowid

        # ===== POPULATE image_large_url FROM DISCOGS =====
        # Fetch the signed full-size image URL now so ebay_list_item doesn't
        # have to call the Discogs API at post time. Failures are non-fatal:
        # the record is still created, and a later backfill can fill the gap.
        if discogs_release_id:
            try:
                discogs_resp = requests.get(
                    f'https://api.discogs.com/releases/{discogs_release_id}',
                    headers={
                        'Authorization': f'Discogs token={os.environ.get("DISCOGS_USER_TOKEN", "")}',
                        'User-Agent': 'PigStyleMusic/1.0',
                    },
                    timeout=10
                )
                if discogs_resp.status_code == 200:
                    images = discogs_resp.json().get('images') or []
                    usable = [i for i in images if (i.get('width') or 0) >= 500 and i.get('uri')]
                    if usable:
                        best = max(usable, key=lambda i: i.get('width') or 0)
                        cursor.execute(
                            "UPDATE records SET image_large_url = ? WHERE id = ?",
                            (best['uri'], record_id)
                        )
                        app.logger.info(
                            f"Record {record_id}: populated image_large_url "
                            f"({best.get('width')}x{best.get('height')})"
                        )
                    else:
                        app.logger.warning(
                            f"Record {record_id}: Discogs release {discogs_release_id} "
                            f"has no image >= 500px; image_large_url left NULL"
                        )
                elif discogs_resp.status_code == 429:
                    app.logger.warning(
                        f"Record {record_id}: Discogs rate-limited during import; "
                        f"image_large_url left NULL (will be picked up by backfill)"
                    )
                else:
                    app.logger.warning(
                        f"Record {record_id}: Discogs release API returned "
                        f"{discogs_resp.status_code}; image_large_url left NULL"
                    )
            except Exception as e:
                app.logger.warning(
                    f"Record {record_id}: Discogs image fetch failed ({e}); "
                    f"image_large_url left NULL"
                )

        # ===== STORE CREDIT / GIFT CARD TRADE-IN LOGIC =====
        store_credit = data.get('store_credit', False)
        gift_card_code = data.get('gift_card_code', '').strip().upper()
        debtor_name = data.get('debtor_name', '').strip()
        total_offer = float(data.get('total_offer', 0))

        if store_credit:
            if not gift_card_code:
                conn.rollback()
                conn.close()
                return jsonify({'status': 'error', 'error': 'Gift card code required for store credit'}), 400

            if not debtor_name:
                conn.rollback()
                conn.close()
                return jsonify({'status': 'error', 'error': 'Debtor name required for store credit'}), 400

            if total_offer <= 0:
                conn.rollback()
                conn.close()
                return jsonify({'status': 'error', 'error': 'Total offer must be greater than 0'}), 400

            store_credit_value = total_offer * 1.5

            cursor.execute('SELECT id FROM accounts WHERE code = ?', ('1050',))
            inventory = cursor.fetchone()
            cursor.execute('SELECT id FROM accounts WHERE code = ?', ('2015',))
            liability = cursor.fetchone()

            if not inventory or not liability:
                conn.rollback()
                conn.close()
                return jsonify({'status': 'error', 'error': 'Required accounts not found'}), 500

            cursor.execute('SELECT id FROM journal_entries WHERE source_type = "gift_card" AND source_id = ?', (gift_card_code,))
            if cursor.fetchone():
                conn.rollback()
                conn.close()
                return jsonify({'status': 'error', 'error': 'Gift card code already exists'}), 400

            value_cents = int(round(store_credit_value * 100))
            today = datetime.now().strftime('%Y-%m-%d')
            trade_notes = data.get('trade_notes', f'Trade-in: {data.get("record_count", 0)} records')

            description = f"{debtor_name} | {gift_card_code} | ${store_credit_value:.2f} | Trade-in: {trade_notes}"

            cursor.execute('''
                INSERT INTO journal_entries (transaction_date, description, source_type, source_id)
                VALUES (?, ?, ?, ?)
            ''', (today, description, 'gift_card', gift_card_code))
            entry_id = cursor.lastrowid

            cursor.execute('''
                INSERT INTO journal_lines (journal_entry_id, account_id, debit_amount, credit_amount)
                VALUES (?, ?, ?, ?)
            ''', (entry_id, inventory['id'], value_cents, 0))

            cursor.execute('''
                INSERT INTO journal_lines (journal_entry_id, account_id, debit_amount, credit_amount)
                VALUES (?, ?, ?, ?)
            ''', (entry_id, liability['id'], 0, value_cents))

            conn.commit()
            conn.close()

            conn2 = get_db()
            cursor2 = conn2.cursor()
            cursor2.execute('''
                SELECT r.*, s.status_name, cs.condition_name as sleeve_condition_name,
                cd.condition_name as disc_condition_name,
                f.name as format_name,
                l.name as location_name
                FROM records r 
                LEFT JOIN d_status s ON r.status_id = s.id
                LEFT JOIN d_condition cs ON r.condition_sleeve_id = cs.id
                LEFT JOIN d_condition cd ON r.condition_disc_id = cd.id 
                LEFT JOIN formats f ON r.format_id = f.id
                LEFT JOIN locations l ON r.location_id = l.id
                WHERE r.id = ?
            ''', (record_id,))
            record = cursor2.fetchone()
            conn2.close()

            return jsonify({
                'status': 'success',
                'record': dict(record) if record else {},
                'message': f'Record added and store credit created: ${store_credit_value:.2f}',
                'store_credit_value': store_credit_value,
                'gift_card_code': gift_card_code,
                'debtor_name': debtor_name,
                'entry_id': entry_id
            })

        conn.commit()

        cursor.execute('''
            SELECT r.*, s.status_name, cs.condition_name as sleeve_condition_name,
            cd.condition_name as disc_condition_name,
            f.name as format_name,
            l.name as location_name
            FROM records r 
            LEFT JOIN d_status s ON r.status_id = s.id
            LEFT JOIN d_condition cs ON r.condition_sleeve_id = cs.id
            LEFT JOIN d_condition cd ON r.condition_disc_id = cd.id 
            LEFT JOIN formats f ON r.format_id = f.id
            LEFT JOIN locations l ON r.location_id = l.id
            WHERE r.id = ?
        ''', (record_id,))

        record = cursor.fetchone()
        conn.close()

        return jsonify({
            'status': 'success',
            'record': dict(record) if record else {},
            'message': f'Record added successfully with ID: {record_id}'
        })

    except Exception as e:
        conn.rollback()
        conn.close()
        return jsonify({'status': 'error', 'error': f"Database error: {str(e)}"}), 500


@app.route('/records', methods=['GET'])
def get_records():
    """Get records with filtering, pagination, and a generic search.

    Search behavior:
      - Pure-digit query (e.g. "696") -> exact match on id OR barcode.
      - Non-numeric query -> LIKE across barcode/artist/title/catalog_number.

    Visibility:
      - visible_only uses a correlated subquery that benefits from
        idx_records_location_status_seen.
      - A record is considered visible if its last_seen date is within
        `visible_within_days` (default 2) of the latest last_seen date
        for status-2 records in the same location. This tolerates
        timezone-induced off-by-one-day differences.
      - An exact numeric ID search bypasses visible_only so stale records
        can still be located by ID.

    Performance:
      - The recursive genre CTE is only built when genre_ids is supplied.
    """
    try:
        conn = get_db()
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        # --- Decide whether we actually need the recursive genre CTE ---
        genre_ids_param = request.args.get('genre_ids')
        genre_id_list = []
        if genre_ids_param:
            genre_id_list = [int(x.strip()) for x in genre_ids_param.split(',') if x.strip()]
        needs_genre_cte = bool(genre_id_list)

        cte_sql = f"WITH RECURSIVE {effective_genre_cte()}" if needs_genre_cte else ""
        lg_join = (
            "LEFT JOIN location_genres lg ON lg.location_id = r.location_id"
            if needs_genre_cte else ""
        )
        effective_genre_select = (
            "lg.effective_genre_id" if needs_genre_cte else "NULL"
        )

        base_query = f"""
            SELECT
                r.*,
                f.name AS format_name,
                s.status_name AS status_name,
                l.name  AS location_name,
                lp.name AS location_parent_name,
                l.genre_id AS location_genre_id,
                {effective_genre_select} AS location_effective_genre_id,
                cd.condition_name AS disc_condition_name,
                cd.abbreviation AS disc_abbr,
                cd.quality_index AS disc_quality,
                cs.condition_name AS sleeve_condition_name,
                cs.abbreviation AS sleeve_abbr,
                cs.quality_index AS sleeve_quality,
                cd.display_name AS disc_display,
                cs.display_name AS sleeve_display,
                u.username AS consignor_username,
                CASE
                    WHEN cd.quality_index IS NOT NULL AND cs.quality_index IS NOT NULL
                    THEN (cd.quality_index + cs.quality_index) / 2.0
                    ELSE NULL
                END AS combined_quality
            FROM records r
            LEFT JOIN formats f ON r.format_id = f.id
            LEFT JOIN d_status s ON r.status_id = s.id
            LEFT JOIN locations l  ON r.location_id = l.id
            LEFT JOIN locations lp ON l.parent_id = lp.id
            {lg_join}
            LEFT JOIN d_condition cd ON r.condition_disc_id = cd.id
            LEFT JOIN d_condition cs ON r.condition_sleeve_id = cs.id
            LEFT JOIN users u ON r.consignor_id = u.id
            WHERE 1=1
        """

        where_clauses = []
        params = []

        # --- Status filter (default: active only) ---
        status_ids = request.args.get('status_ids')
        if status_ids:
            ids = [int(x.strip()) for x in status_ids.split(',') if x.strip()]
            if ids:
                placeholders = ','.join(['?'] * len(ids))
                where_clauses.append(f"r.status_id IN ({placeholders})")
                params.extend(ids)
        else:
            where_clauses.append("r.status_id = ?")
            params.append(2)

        # --- Simple field filters ---
        artist = request.args.get('artist')
        if artist:
            where_clauses.append("r.artist LIKE ?")
            params.append(f'%{artist}%')

        title = request.args.get('title')
        if title:
            where_clauses.append("r.title LIKE ?")
            params.append(f'%{title}%')

        catalog_number = request.args.get('catalog_number')
        if catalog_number:
            where_clauses.append("r.catalog_number LIKE ?")
            params.append(f'%{catalog_number}%')

        barcode = request.args.get('barcode')
        if barcode:
            where_clauses.append("r.barcode = ?")
            params.append(barcode)

        ids_param = request.args.get('id') or request.args.get('ids')
        if ids_param:
            ids = [int(x.strip()) for x in ids_param.split(',') if x.strip()]
            if ids:
                placeholders = ','.join(['?'] * len(ids))
                where_clauses.append(f"r.id IN ({placeholders})")
                params.extend(ids)

        # --- Search: numeric = exact id/barcode; otherwise LIKE ---
        search = request.args.get('search')
        search_stripped = search.strip() if search else ''
        search_is_id = bool(search_stripped and search_stripped.isdigit())
        if search:
            if search_is_id:
                where_clauses.append("(r.id = ? OR r.barcode = ?)")
                params.extend([int(search_stripped), search_stripped])
            else:
                search_like = f'%{search_stripped}%'
                where_clauses.append(
                    "(r.barcode LIKE ? OR r.artist LIKE ? OR r.title LIKE ? OR r.catalog_number LIKE ?)"
                )
                params.extend([search_like, search_like, search_like, search_like])

        # --- Location filter ---
        location_ids = request.args.get('location_ids')
        if location_ids:
            ids = [int(x.strip()) for x in location_ids.split(',') if x.strip()]
            if ids:
                placeholders = ','.join(['?'] * len(ids))
                where_clauses.append(f"r.location_id IN ({placeholders})")
                params.extend(ids)
            else:
                where_clauses.append("1=0")

        # --- Format filter ---
        format_ids = request.args.get('format_ids')
        if format_ids:
            ids = [int(x.strip()) for x in format_ids.split(',') if x.strip()]
            if ids:
                placeholders = ','.join(['?'] * len(ids))
                where_clauses.append(f"r.format_id IN ({placeholders})")
                params.extend(ids)

        # --- Genre filter (only added when CTE is present) ---
        if needs_genre_cte:
            placeholders = ','.join(['?'] * len(genre_id_list))
            where_clauses.append(f"lg.effective_genre_id IN ({placeholders})")
            params.extend(genre_id_list)

        # --- Price filter ---
        max_price = request.args.get('max_price')
        if max_price:
            try:
                max_price_val = float(max_price)
                if max_price_val > 0:
                    where_clauses.append("r.store_price <= ?")
                    params.append(max_price_val)
            except ValueError:
                pass

        # --- Raw discogs genre filter ---
        genres = request.args.get('genres')
        if genres:
            genre_list = [x.strip() for x in genres.split(',') if x.strip()]
            if genre_list:
                or_conditions = []
                for genre in genre_list:
                    or_conditions.append("r.discogs_genre_raw LIKE ?")
                    params.append(f'%{genre}%')
                where_clauses.append(f"({' OR '.join(or_conditions)})")

        require_image = request.args.get('require_image', 'false').lower() == 'true'
        if require_image:
            where_clauses.append("r.image_url IS NOT NULL AND r.image_url != ''")

        # --- Date filters ---
        created_after = request.args.get('created_after')
        if created_after:
            where_clauses.append("date(r.created_at) >= date(?)")
            params.append(created_after)

        last_seen_after = request.args.get('last_seen_after')
        if last_seen_after:
            where_clauses.append("date(r.last_seen) >= date(?)")
            params.append(last_seen_after)

        last_seen_before = request.args.get('last_seen_before')
        if last_seen_before:
            where_clauses.append("date(r.last_seen) <= date(?)")
            params.append(last_seen_before)

        # --- Batch filter ---
        batch_id = request.args.get('batch_id')
        if batch_id is not None:
            batch_id_int = int(batch_id)
            if batch_id_int == -1:
                where_clauses.append("r.batch_id IS NULL")
            else:
                where_clauses.append("r.batch_id = ?")
                params.append(batch_id_int)

        # --- Consignor filter ---
        consignor_id = request.args.get('consignor_id')
        if consignor_id:
            try:
                where_clauses.append("r.consignor_id = ?")
                params.append(int(consignor_id))
            except ValueError:
                pass

        # --- Per-bin visibility rule ---
        # A record is visible if its last_seen date is within
        # `visible_within_days` (default 2) of the latest last_seen date
        # among status-2 records in the same location.
        # Exact numeric ID searches bypass this so stale records can still
        # be located by ID.
        visible_only = request.args.get('visible_only', 'false').lower() == 'true'
        if visible_only and not search_is_id:
            try:
                stale_days = int(request.args.get('visible_within_days', 2))
            except ValueError:
                stale_days = 2
            where_clauses.append(f"""
                r.location_id IS NOT NULL
                AND r.last_seen IS NOT NULL
                AND julianday(date(r.last_seen)) >= (
                    SELECT julianday(MAX(date(y.last_seen))) - {stale_days}
                    FROM records y
                    WHERE y.location_id = r.location_id
                      AND y.status_id = 2
                      AND y.last_seen IS NOT NULL
                )
            """)

        hide_consigned = request.args.get('hide_consigned', 'false').lower() == 'true'
        if hide_consigned:
            where_clauses.append("r.consignor_id IS NULL")

        where_sql = (" AND " + " AND ".join(where_clauses)) if where_clauses else ""

        # --- Count query (uses CTE only when genre filter is present) ---
        count_query = f"""
            {cte_sql}
            SELECT COUNT(*) AS total
            FROM records r
            LEFT JOIN locations l  ON r.location_id = l.id
            LEFT JOIN locations lp ON l.parent_id = lp.id
            {lg_join}
            WHERE 1=1 {where_sql}
        """
        cursor.execute(count_query, params)
        total = cursor.fetchone()['total']

        # --- Ordering ---
        order_by = request.args.get('order_by', 'created_at')
        allowed_order_columns = [
            'id', 'created_at', 'last_seen', 'artist', 'title',
            'store_price', 'status_id', 'format_id',
        ]
        if order_by not in allowed_order_columns:
            order_by = 'created_at'
        order_dir = request.args.get('order_dir', 'DESC').upper()
        if order_dir not in ['ASC', 'DESC']:
            order_dir = 'DESC'
        order_sql = f" ORDER BY r.{order_by} {order_dir}"

        # --- Pagination ---
        limit = request.args.get('limit')
        offset = request.args.get('offset')
        pagination_sql = ""
        if limit is not None:
            pagination_sql += " LIMIT ?"
            params.append(int(limit))
        if offset is not None:
            pagination_sql += " OFFSET ?"
            params.append(int(offset))

        final_query = f"""
            {cte_sql}
            {base_query} {where_sql} {order_sql} {pagination_sql}
        """
        cursor.execute(final_query, params)
        rows = cursor.fetchall()

        records = []
        for row in rows:
            rec = dict(row)
            rec['location_display'] = build_location_display(
                rec.get('location_parent_name'),
                rec.get('location_name'),
            )
            records.append(rec)

        conn.close()

        return jsonify({
            'status': 'success',
            'total': total,
            'count': len(records),
            'records': records,
        })

    except Exception as e:
        app.logger.error(f"Error in get_records: {e}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/returns/process', methods=['POST'])
@login_required
@role_required(['admin'])
def process_return():
    """Validate a return/mixed transaction. Does NOT commit."""
    try:
        data = request.json or {}
        transaction_type = (data.get('transaction_type') or 'return').lower()
        if transaction_type not in ('return', 'mixed'):
            return jsonify({'status': 'error', 'error': 'transaction_type must be return or mixed'}), 400

        sale_items = data.get('sale_items') or []
        return_items = data.get('return_items') or []

        if transaction_type == 'mixed' and not sale_items:
            return jsonify({'status': 'error', 'error': 'mixed transaction requires sale_items'}), 400
        if not return_items:
            return jsonify({'status': 'error', 'error': 'return_items is required'}), 400

        refund_method = (data.get('refund_method') or 'cash').lower()
        if refund_method != 'cash':
            return jsonify({'status': 'error', 'error': 'Only cash refunds supported at this time'}), 400

        sale_subtotal = sum(float(i.get('price') or 0) * float(i.get('quantity') or 1) for i in sale_items)
        return_subtotal = sum(float(i.get('price') or 0) * float(i.get('quantity') or 1) for i in return_items)

        try:
            sale_tax = float(data.get('sale_tax') or 0)
        except (TypeError, ValueError):
            sale_tax = 0.0
        try:
            return_tax = float(data.get('return_tax') or 0)
        except (TypeError, ValueError):
            return_tax = 0.0
        if sale_tax < 0 or return_tax < 0:
            return jsonify({'status': 'error', 'error': 'tax values cannot be negative'}), 400

        disc_pct = float(data.get('discount_percent') or 0)
        disc_amt = float(data.get('discount_amount') or 0)
        if disc_pct > 0:
            disc_total = round((sale_subtotal + sale_tax) * (disc_pct / 100.0), 2)
        elif disc_amt > 0:
            disc_total = round(min(disc_amt, sale_subtotal + sale_tax), 2)
        else:
            disc_total = 0.0

        sale_total = round(sale_subtotal + sale_tax - disc_total, 2)
        return_total = round(return_subtotal + return_tax, 2)
        net_total = round(sale_total - return_total, 2)

        conn = get_db()
        cursor = conn.cursor()

        record_status_updates = []
        for item in return_items:
            if item.get('type') != 'record':
                continue
            rec_id = item.get('original_id') or item.get('id')
            if not rec_id:
                conn.close()
                return jsonify({'status': 'error', 'error': 'record return item missing original_id'}), 400
            cursor.execute('SELECT id, status_id FROM records WHERE id = ?', (rec_id,))
            row = cursor.fetchone()
            if not row:
                conn.close()
                return jsonify({'status': 'error', 'error': f'Record {rec_id} not found'}), 404
            if row['status_id'] not in (3, 4, 5):
                conn.close()
                return jsonify({
                    'status': 'error',
                    'error': f'Record {rec_id} is not in a sold state (status_id={row["status_id"]})'
                }), 400
            return_to_stock = bool(item.get('return_to_stock', True))
            record_status_updates.append({
                'record_id': rec_id,
                'from_status': row['status_id'],
                'to_status': 2 if return_to_stock else row['status_id'],
                'return_to_stock': return_to_stock,
            })

        conn.close()

        return_id = str(uuid.uuid4())
        order_id = str(uuid.uuid4()) if sale_items else None

        date_str = datetime.now().strftime('%Y%m%d')
        rand4 = ''.join(random.choices(string.ascii_uppercase + string.digits, k=4))
        order_number = f"PS-{date_str}-{rand4}"
        return_number = f"RT-{date_str}-{rand4}"

        return jsonify({
            'status': 'success',
            'return_id': return_id,
            'order_id': order_id,
            'order_number': order_number,
            'return_number': return_number,
            'transaction_type': transaction_type,
            'sale_subtotal': round(sale_subtotal, 2),
            'sale_tax': round(sale_tax, 2),
            'sale_discount': round(disc_total, 2),
            'sale_total': sale_total,
            'return_subtotal': round(return_subtotal, 2),
            'return_tax': round(return_tax, 2),
            'return_total': return_total,
            'net_total': net_total,
            'refund_method': refund_method,
            'record_status_updates': record_status_updates,
        }), 200

    except Exception as e:
        app.logger.error(f"process_return error: {e}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/returns/complete', methods=['POST'])
@login_required
@role_required(['admin'])
def complete_return():
    """Commit a return/mixed transaction using journal_entries_simple.

    Account codes:
      1015  Cash - Register (Sales)
      1050  Inventory
      4001  Sales Revenue - Cash
      4090  Sales Returns (contra-revenue)
      2020  Sales Tax Payable
      5000  Cost of Goods Sold

    journal_entries_simple shape:
      post_from = credit side (money leaves)
      post_to   = debit side  (money arrives)
      amount    = cents

    After commit, best-effort delete Discogs listings for the SALE side
    only. Returned records keep (or regain) their listings. Failures are
    reported in `discogs_cleanup`, never fatal.
    """
    try:
        data = request.json or {}
        transaction_type = (data.get('transaction_type') or 'return').lower()
        return_id = data.get('return_id')
        order_id = data.get('order_id')
        order_number = data.get('order_number') or f"PS-{datetime.now().strftime('%Y%m%d')}-MIX"
        return_number = data.get('return_number') or f"RT-{datetime.now().strftime('%Y%m%d')}-MIX"
        sale_items = data.get('sale_items') or []
        return_items = data.get('return_items') or []
        refund_method = (data.get('refund_method') or 'cash').lower()

        if not return_id:
            return jsonify({'status': 'error', 'error': 'return_id required'}), 400
        if not return_items and not sale_items:
            return jsonify({'status': 'error', 'error': 'transaction has no items'}), 400
        if refund_method != 'cash':
            return jsonify({'status': 'error', 'error': 'Only cash refunds supported'}), 400

        sale_subtotal = sum(float(i.get('price') or 0) * float(i.get('quantity') or 1) for i in sale_items)
        return_subtotal = sum(float(i.get('price') or 0) * float(i.get('quantity') or 1) for i in return_items)

        try:
            sale_tax = float(data.get('sale_tax') or 0)
        except (TypeError, ValueError):
            sale_tax = 0.0
        try:
            return_tax = float(data.get('return_tax') or 0)
        except (TypeError, ValueError):
            return_tax = 0.0
        if sale_tax < 0 or return_tax < 0:
            return jsonify({'status': 'error', 'error': 'tax values cannot be negative'}), 400

        disc_pct = float(data.get('discount_percent') or 0)
        disc_amt = float(data.get('discount_amount') or 0)
        if disc_pct > 0:
            disc_total = round((sale_subtotal + sale_tax) * (disc_pct / 100.0), 2)
        elif disc_amt > 0:
            disc_total = round(min(disc_amt, sale_subtotal + sale_tax), 2)
        else:
            disc_total = 0.0

        sale_total = round(sale_subtotal + sale_tax - disc_total, 2)
        return_total = round(return_subtotal + return_tax, 2)
        net_total = round(sale_total - return_total, 2)

        # Record ids that were sold in this transaction — used for Discogs cleanup.
        sale_record_ids = []

        conn = get_db()
        cursor = conn.cursor()

        try:
            cursor.execute("BEGIN TRANSACTION")

            # --- 1) Sale side ---
            if sale_items:
                if not order_id:
                    conn.rollback()
                    return jsonify({'status': 'error', 'error': 'order_id required for mixed transaction'}), 400
                cursor.execute('''
                    INSERT INTO orders (
                        id, order_number, customer_name, customer_email, shipping_method,
                        subtotal, tax, total, payment_status, order_status,
                        notes, created_at, updated_at, notified, channel
                    ) VALUES (?, ?, ?, ?, 'pickup', ?, ?, ?, 'paid', 'completed',
                              ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 0, 'admin_checkout')
                ''', (
                    order_id, order_number,
                    data.get('customer_name') or 'Walk-in Customer',
                    '',
                    round(sale_subtotal, 2), sale_tax, sale_total,
                    f"Admin checkout - {session.get('username','admin')} - Cash: ${sale_total:.2f}",
                ))
                for it in sale_items:
                    cursor.execute('''
                        INSERT INTO order_items (order_id, record_id, record_title, record_artist,
                                                 record_condition, price_at_time, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                    ''', (
                        order_id,
                        it.get('original_id') or it.get('id'),
                        it.get('title'),
                        it.get('artist'),
                        it.get('condition'),
                        float(it.get('price') or 0),
                    ))
                    if it.get('type') == 'record' and (it.get('original_id') or it.get('id')):
                        rid = it.get('original_id') or it.get('id')
                        sale_record_ids.append(rid)
                        cursor.execute('''
                            UPDATE records SET status_id = 3, date_sold = ?
                            WHERE id = ? AND status_id = 2
                        ''', (datetime.now().strftime('%Y-%m-%d'), rid))

            # --- 2) Return side — flip status for return_to_stock ---
            record_status_updates = []
            for item in return_items:
                if item.get('type') != 'record':
                    continue
                rec_id = item.get('original_id') or item.get('id')
                if not rec_id:
                    continue
                return_to_stock = bool(item.get('return_to_stock', True))
                cursor.execute('SELECT id, status_id FROM records WHERE id = ?', (rec_id,))
                row = cursor.fetchone()
                if not row:
                    conn.rollback()
                    return jsonify({'status': 'error', 'error': f'Record {rec_id} not found'}), 404
                if return_to_stock:
                    cursor.execute('''
                        UPDATE records
                        SET status_id = 2, date_sold = NULL, last_seen = ?
                        WHERE id = ?
                    ''', (datetime.now().strftime('%Y-%m-%d %H:%M:%S'), rec_id))
                    record_status_updates.append({
                        'record_id': rec_id,
                        'from_status': row['status_id'],
                        'to_status': 2,
                    })

            # --- 3) Account lookups ---
            def acct(code):
                cursor.execute("SELECT id FROM accounts WHERE code = ?", (code,))
                r = cursor.fetchone()
                return r['id'] if r else None

            cash_id      = acct('1015')
            inventory_id = acct('1050')
            revenue_id   = acct('4001')
            returns_id   = acct('4090')
            tax_liab_id  = acct('2020')
            cogs_id      = acct('5000')

            if not cash_id:
                conn.rollback()
                return jsonify({'status': 'error', 'error': 'Cash account 1015 not found'}), 500
            if not revenue_id:
                conn.rollback()
                return jsonify({'status': 'error', 'error': 'Revenue account 4001 not found'}), 500

            today = datetime.now().strftime('%Y-%m-%d')

            # --- 3a) Sale journal (Revenue + Tax -> Cash) ---
            if sale_items:
                rev_credit = round(sale_total - sale_tax, 2)
                if rev_credit > 0:
                    cursor.execute('''
                        INSERT INTO journal_entries_simple (
                            transaction_date, description, source_type, source_id,
                            post_from, post_to, amount
                        ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    ''', (
                        today,
                        f"Admin sale {order_number} | cash ${sale_total:.2f} | revenue ${rev_credit:.2f}",
                        'sale',
                        str(order_id),
                        revenue_id,
                        cash_id,
                        int(round(rev_credit * 100)),
                    ))
                if tax_liab_id and sale_tax > 0:
                    cursor.execute('''
                        INSERT INTO journal_entries_simple (
                            transaction_date, description, source_type, source_id,
                            post_from, post_to, amount
                        ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    ''', (
                        today,
                        f"Admin sale {order_number} | sales tax ${sale_tax:.2f}",
                        'sale_tax',
                        str(order_id),
                        tax_liab_id,
                        cash_id,
                        int(round(sale_tax * 100)),
                    ))

            # --- 3b) Return journal (Cash -> Sales Returns, Cash -> Tax) ---
            rev_debit = round(return_total - return_tax, 2)
            if rev_debit > 0:
                cursor.execute('''
                    INSERT INTO journal_entries_simple (
                        transaction_date, description, source_type, source_id,
                        post_from, post_to, amount
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ''', (
                    today,
                    f"Return {return_number} | refund ${return_total:.2f} | revenue ${rev_debit:.2f}",
                    'return',
                    str(return_id),
                    cash_id,
                    returns_id,
                    int(round(rev_debit * 100)),
                ))
            if tax_liab_id and return_tax > 0:
                cursor.execute('''
                    INSERT INTO journal_entries_simple (
                        transaction_date, description, source_type, source_id,
                        post_from, post_to, amount
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ''', (
                    today,
                    f"Return {return_number} | sales tax refund ${return_tax:.2f}",
                    'return_tax',
                    str(return_id),
                    cash_id,
                    tax_liab_id,
                    int(round(return_tax * 100)),
                ))

            # --- 3c) Inventory restoration (COGS -> Inventory) ---
            restored_cost = 0.0
            try:
                new_rate, used_rate = get_cogs_rates()
            except Exception:
                new_rate, used_rate = 0.0, 0.0
            for item in return_items:
                if item.get('type') != 'record' or not item.get('return_to_stock', True):
                    continue
                rec_id = item.get('original_id') or item.get('id')
                if not rec_id:
                    continue
                cursor.execute('SELECT store_price FROM records WHERE id = ?', (rec_id,))
                r = cursor.fetchone()
                if r:
                    restored_cost += float(r['store_price'] or 0) * used_rate
            restored_cost = round(restored_cost, 2)

            if inventory_id and cogs_id and restored_cost > 0:
                cursor.execute('''
                    INSERT INTO journal_entries_simple (
                        transaction_date, description, source_type, source_id,
                        post_from, post_to, amount
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ''', (
                    today,
                    f"Inventory restored from return {return_number}",
                    'return_inventory',
                    str(return_id),
                    cogs_id,
                    inventory_id,
                    int(round(restored_cost * 100)),
                ))

            conn.commit()

        except Exception as e:
            conn.rollback()
            raise
        finally:
            conn.close()

        # ============================================================
        # DISCOGS CLEANUP — sale side only, best-effort, never fatal.
        # Runs AFTER the transaction is committed.
        # ============================================================
        discogs_cleanup = {
            'checked': len(sale_record_ids),
            'deleted': 0,
            'failed': 0,
            'skipped': 0,
            'results': [],
        }

        if sale_record_ids:
            try:
                TOKEN = os.environ.get('DISCOGS_USER_TOKEN')
                if not TOKEN:
                    for rid in sale_record_ids:
                        discogs_cleanup['skipped'] += 1
                        discogs_cleanup['results'].append({
                            'record_id': rid,
                            'had_listing': False,
                            'listing_id': None,
                            'status': 'skipped',
                            'error': 'Discogs token not configured',
                        })
                else:
                    headers = {
                        'Authorization': f'Discogs token={TOKEN}',
                        'User-Agent': 'PigStyleMusic/1.0'
                    }
                    conn2 = get_db()
                    try:
                        cur2 = conn2.cursor()
                        for rid in sale_record_ids:
                            entry = {
                                'record_id': rid,
                                'had_listing': False,
                                'listing_id': None,
                                'status': 'skipped',
                                'error': None,
                            }
                            try:
                                cur2.execute(
                                    'SELECT discogs_listing_id FROM records WHERE id = ?',
                                    (rid,)
                                )
                                row = cur2.fetchone()
                                listing_id = row['discogs_listing_id'] if row else None

                                if not listing_id:
                                    discogs_cleanup['skipped'] += 1
                                    entry['status'] = 'skipped'
                                    discogs_cleanup['results'].append(entry)
                                    continue

                                entry['had_listing'] = True
                                entry['listing_id'] = listing_id

                                try:
                                    r = requests.delete(
                                        f'https://api.discogs.com/marketplace/listings/{listing_id}',
                                        headers=headers,
                                        timeout=15
                                    )
                                    if r.status_code in (200, 204, 404):
                                        cur2.execute(
                                            'UPDATE records SET discogs_listing_id = NULL WHERE id = ?',
                                            (rid,)
                                        )
                                        conn2.commit()
                                        discogs_cleanup['deleted'] += 1
                                        entry['status'] = 'deleted'
                                    else:
                                        discogs_cleanup['failed'] += 1
                                        entry['status'] = 'failed'
                                        entry['error'] = f'HTTP {r.status_code}: {r.text[:200]}'
                                except Exception as e:
                                    discogs_cleanup['failed'] += 1
                                    entry['status'] = 'failed'
                                    entry['error'] = str(e)

                                discogs_cleanup['results'].append(entry)

                            except Exception as e:
                                discogs_cleanup['failed'] += 1
                                entry['status'] = 'failed'
                                entry['error'] = f'DB lookup failed: {e}'
                                discogs_cleanup['results'].append(entry)
                    finally:
                        conn2.close()
            except Exception as e:
                app.logger.error(f"Discogs cleanup block raised for return {return_id}: {e}")
                app.logger.error(traceback.format_exc())

        return jsonify({
            'status': 'success',
            'return_id': return_id,
            'order_id': order_id,
            'transaction_type': transaction_type,
            'net_total': net_total,
            'refunded': net_total < 0,
            'refunded_amount': round(abs(net_total), 2) if net_total < 0 else 0.0,
            'record_status_updates': record_status_updates,
            'discogs_cleanup': discogs_cleanup,
        }), 200

    except Exception as e:
        app.logger.error(f"complete_return error: {e}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/genres-with-records', methods=['GET'])
def get_genres_with_records():
    """Genres that have visible Active records. Applies the per-bin
    last_seen rule unconditionally (location_id NOT NULL, last_seen NOT NULL,
    and last_seen = bin max), plus the effective-genre resolution.
    """
    try:
        conn = get_db()
        cursor = conn.cursor()

        location_ids = request.args.get('location_ids')
        status_ids = request.args.get('status_ids')

        if status_ids:
            status_id_list = [int(x.strip()) for x in status_ids.split(',') if x.strip()]
        else:
            status_id_list = [2]

        query = f"""
            WITH RECURSIVE {effective_genre_cte()}
            SELECT
                g.id,
                g.name,
                COUNT(r.id) AS record_count
            FROM genres g
            INNER JOIN location_genres lg ON lg.effective_genre_id = g.id
            INNER JOIN records r ON r.location_id = lg.location_id
            WHERE 1=1
        """
        params = []

        placeholders = ','.join(['?'] * len(status_id_list))
        query += f' AND r.status_id IN ({placeholders})'
        params.extend(status_id_list)

        if location_ids:
            ids = [int(x.strip()) for x in location_ids.split(',') if x.strip()]
            if ids:
                placeholders = ','.join(['?'] * len(ids))
                query += f' AND r.location_id IN ({placeholders})'
                params.extend(ids)

        # Per-bin visibility (same rule as /records visible_only=true)
        query += '''
            AND r.location_id IS NOT NULL
            AND r.last_seen IS NOT NULL
            AND date(r.last_seen) = (
                SELECT MAX(date(y.last_seen))
                FROM records y
                WHERE y.location_id = r.location_id
                  AND y.status_id = 2
                  AND y.last_seen IS NOT NULL
            )
        '''

        query += ' GROUP BY g.id, g.name HAVING COUNT(r.id) > 0 ORDER BY g.name'

        cursor.execute(query, params)
        results = cursor.fetchall()
        conn.close()

        genres = [{'id': row['id'], 'name': row['name'], 'record_count': row['record_count']} for row in results]

        return jsonify({
            'status': 'success',
            'genres': genres,
            'visibility_applied': True,
        })

    except Exception as e:
        app.logger.error(f"Error getting genres with records: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/formats-with-records', methods=['GET'])
def get_formats_with_records():
    """Formats that have visible Active records. Applies the per-bin
    last_seen rule unconditionally (location_id NOT NULL, last_seen NOT NULL,
    and last_seen = bin max). Format comes from records.format_id only.
    """
    try:
        conn = get_db()
        cursor = conn.cursor()

        location_ids = request.args.get('location_ids')
        status_ids = request.args.get('status_ids')

        if status_ids:
            status_id_list = [int(x.strip()) for x in status_ids.split(',') if x.strip()]
        else:
            status_id_list = [2]

        query = '''
            SELECT
                f.id,
                f.name,
                COUNT(r.id) AS record_count
            FROM formats f
            INNER JOIN records r ON r.format_id = f.id
            WHERE 1=1
        '''
        params = []

        placeholders = ','.join(['?'] * len(status_id_list))
        query += f' AND r.status_id IN ({placeholders})'
        params.extend(status_id_list)

        if location_ids:
            ids = [int(x.strip()) for x in location_ids.split(',') if x.strip()]
            if ids:
                placeholders = ','.join(['?'] * len(ids))
                query += f' AND r.location_id IN ({placeholders})'
                params.extend(ids)

        # Per-bin visibility (same rule as /records visible_only=true)
        query += '''
            AND r.location_id IS NOT NULL
            AND r.last_seen IS NOT NULL
            AND date(r.last_seen) = (
                SELECT MAX(date(y.last_seen))
                FROM records y
                WHERE y.location_id = r.location_id
                  AND y.status_id = 2
                  AND y.last_seen IS NOT NULL
            )
        '''

        query += ' GROUP BY f.id, f.name HAVING COUNT(r.id) > 0 ORDER BY f.name'

        cursor.execute(query, params)
        results = cursor.fetchall()
        conn.close()

        formats = [{'id': row['id'], 'name': row['name'], 'record_count': row['record_count']} for row in results]

        return jsonify({
            'status': 'success',
            'formats': formats,
            'visibility_applied': True,
        })

    except Exception as e:
        app.logger.error(f"Error getting formats with records: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/stats/last-seen-distribution', methods=['GET'])
def get_last_seen_distribution_stats():
    """Get distribution of active records by weeks since last seen"""
    conn = get_db()
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT last_seen
        FROM records
        WHERE status_id = 2 AND last_seen IS NOT NULL
    ''')
    
    records = cursor.fetchall()
    conn.close()
    
    today = datetime.now().date()
    week_counts = {}
    
    for record in records:
        last_seen_str = record['last_seen']
        try:
            if isinstance(last_seen_str, str):
                last_seen = datetime.strptime(last_seen_str.split('T')[0], '%Y-%m-%d').date()
            else:
                last_seen = last_seen_str
            days_ago = (today - last_seen).days
            weeks_ago = days_ago // 7
            week_counts[weeks_ago] = week_counts.get(weeks_ago, 0) + 1
        except Exception as e:
            app.logger.error(f"Error parsing last_seen date {last_seen_str}: {e}")
            continue
    
    if not week_counts:
        return jsonify({'status': 'success', 'week_numbers': [], 'counts': []})
    
    max_week = max(week_counts.keys())
    week_numbers = list(range(max_week + 1))
    counts = [week_counts.get(week, 0) for week in week_numbers]
    
    return jsonify({
        'status': 'success',
        'week_numbers': week_numbers,
        'counts': counts
    })
 
# ==================== MARKUP ANALYSIS ENDPOINT ====================
@app.route('/api/markup-analysis', methods=['GET'])
def get_markup_analysis():
    """Get data for markup curve and distribution charts - filtered like posting."""
    try:
        from datetime import date, datetime, timedelta

        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT days_old, markup_percent FROM markup_rules ORDER BY days_old ASC')
        rules = cursor.fetchall()
        rules_list = [(r['days_old'], r['markup_percent']) for r in rules]
        max_rule_days = max([r[0] for r in rules_list]) if rules_list else 0

        if not rules_list:
            conn.close()
            return jsonify({
                'status': 'success',
                'curve_points': [],
                'distribution': {},
                'age_distribution': {},
                'active_records_count': 0,
                'rules_count': 0,
                'warning': 'No markup rules configured'
            })

        cutoff_param = request.args.get('cutoff')
        if cutoff_param:
            try:
                cutoff_date = datetime.strptime(cutoff_param, '%Y-%m-%d').date()
            except ValueError:
                cutoff_date = date.today() - timedelta(days=30)
        else:
            cutoff_date = date.today() - timedelta(days=30)

        cutoff_str = cutoff_date.strftime('%Y-%m-%d')

        cursor.execute('''
            SELECT created_at, store_price 
            FROM records 
            WHERE status_id = 2
              AND (consignor_id IS NULL OR consignor_id = 1)
              AND last_seen IS NOT NULL
              AND date(last_seen) >= ?
              AND location_id IS NOT NULL
              AND created_at IS NOT NULL
        ''', (cutoff_str,))
        records = cursor.fetchall()
        conn.close()

        today = date.today()
        record_ages = []
        total_days = 0

        for rec in records:
            created_at = rec['created_at']
            if isinstance(created_at, str):
                try:
                    created_date = datetime.strptime(created_at.split('T')[0], '%Y-%m-%d').date()
                except:
                    try:
                        created_date = datetime.strptime(created_at, '%Y-%m-%d %H:%M:%S').date()
                    except:
                        continue
            else:
                created_date = created_at

            days_old = (today - created_date).days
            if days_old < 0:
                days_old = 0
            record_ages.append(days_old)
            total_days += days_old

        age_stats = {
            'min_days': min(record_ages) if record_ages else 0,
            'max_days': max(record_ages) if record_ages else 0,
            'avg_days': round(total_days / len(record_ages), 1) if record_ages else 0,
            'total_records': len(record_ages)
        }

        chart_max_days = max(max(record_ages) if record_ages else 0, max_rule_days, 365) + 30

        def get_markup(days):
            if days <= rules_list[0][0]:
                return rules_list[0][1]
            if days >= rules_list[-1][0]:
                return rules_list[-1][1]
            for i in range(len(rules_list)-1):
                x1, y1 = rules_list[i]
                x2, y2 = rules_list[i+1]
                if x1 <= days <= x2:
                    if x2 == x1:
                        return y1
                    t = (days - x1) / (x2 - x1)
                    return y1 + t * (y2 - y1)
            return rules_list[-1][1]

        curve_points = []
        for d in range(0, chart_max_days + 1):
            curve_points.append({
                'days': d,
                'markup_percent': round(get_markup(d), 1)
            })

        distribution = {}
        for age in record_ages:
            markup = get_markup(age)
            bucket = round(markup / 5) * 5
            label = f"+{bucket}%" if bucket >= 0 else f"{bucket}%"
            distribution[label] = distribution.get(label, 0) + 1

        age_distribution = {}
        for age in record_ages:
            bucket_start = (age // 30) * 30
            bucket_end = bucket_start + 29
            key = f"{bucket_start}-{bucket_end}"
            age_distribution[key] = age_distribution.get(key, 0) + 1

        return jsonify({
            'status': 'success',
            'curve_points': curve_points,
            'distribution': distribution,
            'age_distribution': age_distribution,
            'active_records_count': len(record_ages),
            'rules_count': len(rules_list),
            'max_days': max(record_ages) if record_ages else 0,
            'max_rule_days': max_rule_days,
            'chart_max_days': chart_max_days,
            'age_stats': age_stats,
            'cutoff_date': cutoff_str,
            'records_with_data': len(record_ages)
        })

    except Exception as e:
        app.logger.error(f"Error in markup analysis: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500


# Create upload folder for bills of sale if not exists
BILLS_UPLOAD_FOLDER = os.path.join(os.path.dirname(__file__), 'static', 'uploads', 'bills')
os.makedirs(BILLS_UPLOAD_FOLDER, exist_ok=True)

def parse_purchase_from_journal(entry):
    """
    Given a journal entry row (sqlite3.Row), parse the description
    to extract purchase fields. Returns a dict.
    """
    row = dict(entry)
    
    desc = row.get('description')
    if desc is None:
        desc = ''
    else:
        desc = str(desc)
    
    purchase = {
        'id': row.get('id'),
        'purchase_date': row.get('transaction_date', ''),
        'seller_name': 'Unknown',
        'seller_contact': '',
        'amount_spent': 0.0,
        'description': '',
        'bill_of_sale_path': None,
        'created_at': row.get('created_at') or row.get('transaction_date', '')
    }
    
    parts = desc.split('|')
    for part in parts:
        part = part.strip()
        if part.startswith('seller:'):
            purchase['seller_name'] = part.split(':', 1)[1].strip()
        elif part.startswith('contact:'):
            purchase['seller_contact'] = part.split(':', 1)[1].strip()
        elif part.startswith('amount:'):
            try:
                purchase['amount_spent'] = float(part.split(':', 1)[1].strip())
            except:
                pass
        elif part.startswith('date:'):
            purchase['purchase_date'] = part.split(':', 1)[1].strip()
        elif part.startswith('desc:'):
            purchase['description'] = part.split(':', 1)[1].strip()
        elif part.startswith('bill:'):
            purchase['bill_of_sale_path'] = part.split(':', 1)[1].strip()
    
    if purchase['seller_name'] == 'Unknown':
        import re
        match = re.search(r'Inventory purchase from (.*?)(?:\||$)', desc)
        if match:
            purchase['seller_name'] = match.group(1).strip()
    
    return purchase
 

@app.route('/api/inventory-purchases', methods=['GET'])
@login_required
@role_required(['admin'])
def get_inventory_purchases():
    try:
        start_date = request.args.get('start_date')
        end_date = request.args.get('end_date')
        seller_name = request.args.get('seller_name', '').strip()
        limit = request.args.get('limit', 100, type=int)
        offset = request.args.get('offset', 0, type=int)

        conn = get_db()
        cursor = conn.cursor()

        query = '''
            SELECT 
                p.id,
                p.seller_name,
                p.seller_contact,
                p.description,
                p.bill_of_sale_path,
                p.created_at,
                p.updated_at,
                p.payment_method,
                p.purchase_type,
                p.expense_account_id,
                ea.name AS expense_account_name,
                COUNT(r.id) as record_count,
                COALESCE(
                    (SELECT amount / 100.0 
                     FROM journal_entries_simple jes
                     WHERE jes.source_type = 'purchase'
                       AND jes.source_id = CAST(p.id AS TEXT)
                     LIMIT 1), 
                    0
                ) as amount_spent
            FROM purchases p
            LEFT JOIN records r ON r.batch_id = p.id
            LEFT JOIN accounts ea ON ea.id = p.expense_account_id
            WHERE 1=1
        '''
        params = []

        if start_date:
            query += ' AND p.created_at >= ?'
            params.append(start_date)
        if end_date:
            query += ' AND p.created_at <= ?'
            params.append(end_date)
        if seller_name:
            query += ' AND p.seller_name LIKE ?'
            params.append(f'%{seller_name}%')

        query += ' GROUP BY p.id ORDER BY p.created_at DESC LIMIT ? OFFSET ?'
        params.extend([limit, offset])

        cursor.execute(query, params)
        rows = cursor.fetchall()

        purchases = []
        for row in rows:
            purchases.append({
                'id': row['id'],
                'seller_name': row['seller_name'] or '',
                'seller_contact': row['seller_contact'] or '',
                'description': row['description'] or '',
                'bill_of_sale_path': row['bill_of_sale_path'],
                'amount_spent': float(row['amount_spent'] or 0),
                'payment_method': row['payment_method'] or 'cash',
                'purchase_type': row['purchase_type'] or 'inventory',
                'expense_account_id': row['expense_account_id'],
                'expense_account_name': row['expense_account_name'] or '',
                'created_at': row['created_at'],
                'updated_at': row['updated_at'],
                'record_count': row['record_count'] or 0
            })

        count_query = 'SELECT COUNT(*) as total FROM purchases WHERE 1=1'
        count_params = []
        if start_date:
            count_query += ' AND created_at >= ?'
            count_params.append(start_date)
        if end_date:
            count_query += ' AND created_at <= ?'
            count_params.append(end_date)
        if seller_name:
            count_query += ' AND seller_name LIKE ?'
            count_params.append(f'%{seller_name}%')

        cursor.execute(count_query, count_params)
        total = cursor.fetchone()['total']
        conn.close()

        return jsonify({
            'status': 'success',
            'purchases': purchases,
            'total': total,
            'limit': limit,
            'offset': offset
        })
    except Exception as e:
        app.logger.error(f"Error getting inventory purchases: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/inventory-purchases', methods=['POST'])
@login_required
@role_required(['admin'])
def create_inventory_purchase():
    try:
        data = request.get_json() or {}

        seller_name = (data.get('seller_name') or '').strip()
        seller_contact = (data.get('seller_contact') or '').strip()
        description_text = (data.get('description') or '').strip()

        amount_spent = float(data.get('amount_spent', 0) or 0)
        if amount_spent < 0:
            return jsonify({'status': 'error', 'error': 'amount_spent cannot be negative'}), 400

        payment_method = (data.get('payment_method') or 'cash').lower()
        if payment_method not in ('cash', 'bank', 'store_credit'):
            return jsonify({'status': 'error', 'error': 'Invalid payment_method'}), 400

        purchase_type = (data.get('purchase_type') or 'inventory').lower()
        if purchase_type not in ('inventory', 'expense'):
            return jsonify({'status': 'error', 'error': 'Invalid purchase_type'}), 400

        if purchase_type == 'expense' and payment_method == 'store_credit':
            return jsonify({'status': 'error',
                            'error': 'Expense purchases cannot be paid with store credit'}), 400

        expense_account_id = None
        if purchase_type == 'expense':
            expense_account_id = data.get('expense_account_id')
            if not expense_account_id:
                return jsonify({'status': 'error', 'error': 'expense_account_id is required'}), 400
            conn_tmp = get_db()
            cur_tmp = conn_tmp.cursor()
            cur_tmp.execute('SELECT id, code FROM accounts WHERE id = ?', (expense_account_id,))
            acct_row = cur_tmp.fetchone()
            conn_tmp.close()
            if not acct_row:
                return jsonify({'status': 'error', 'error': 'Expense account not found'}), 400
            if acct_row['code'] == '5000':
                return jsonify({'status': 'error',
                                'error': 'COGS (5000) is posted automatically at sale time; '
                                         'pick another expense account'}), 400

        purchase_date = data.get('purchase_date') or datetime.now().strftime('%Y-%m-%d')

        conn = get_db()
        cursor = conn.cursor()

        cursor.execute('''
            INSERT INTO purchases (seller_name, seller_contact, description, payment_method,
                                   purchase_type, expense_account_id, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
        ''', (seller_name, seller_contact, description_text, payment_method,
              purchase_type, expense_account_id))
        purchase_id = cursor.lastrowid

        if amount_spent > 0:
            desc = (f"{'Expense' if purchase_type == 'expense' else 'Inventory'} purchase | "
                    f"seller: {seller_name} | contact: {seller_contact} | "
                    f"amount: {amount_spent:.2f} | date: {purchase_date} | desc: {description_text}")

            CREDIT_CODE = {
                'cash':         '1017',   # Cash - Register (Purchases)
                'bank':         '1010',   # Bluevine Bank  (use '1025' for FNBO)
                'store_credit': '2015',   # Store Credit Liability
            }
            credit_code = CREDIT_CODE[payment_method]
            cursor.execute('SELECT id FROM accounts WHERE code = ?', (credit_code,))
            credit_row = cursor.fetchone()
            if not credit_row:
                conn.rollback(); conn.close()
                return jsonify({'status': 'error', 'error': f'Account ({credit_code}) not found'}), 500
            credit_id = credit_row['id']

            if purchase_type == 'expense':
                debit_id = expense_account_id
            else:
                cursor.execute('SELECT id FROM accounts WHERE code = ?', ('1050',))
                inventory_row = cursor.fetchone()
                if not inventory_row:
                    conn.rollback(); conn.close()
                    return jsonify({'status': 'error', 'error': 'Inventory account (1050) not found'}), 500
                debit_id = inventory_row['id']

            cursor.execute('''
                INSERT INTO journal_entries_simple
                    (transaction_date, description, source_type, source_id,
                     post_from, post_to, amount)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (purchase_date, desc, 'purchase', str(purchase_id),
                  credit_id, debit_id, int(round(amount_spent * 100))))

        conn.commit()
        conn.close()

        return jsonify({
            'status': 'success',
            'message': 'Purchase recorded',
            'purchase_id': purchase_id,
            'amount_spent': amount_spent,
            'payment_method': payment_method,
            'purchase_type': purchase_type
        })
    except Exception as e:
        app.logger.error(f"Error creating purchase: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/purchases/<int:purchase_id>', methods=['DELETE'])
@login_required
@role_required(['admin'])
def delete_purchase(purchase_id):
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT id FROM records WHERE batch_id = ?', (purchase_id,))
        records = cursor.fetchall()
        
        cursor.execute('UPDATE records SET batch_id = NULL WHERE batch_id = ?', (purchase_id,))
        unlinked_count = cursor.rowcount
        
        cursor.execute('DELETE FROM purchases WHERE id = ?', (purchase_id,))
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'message': f'Purchase #{purchase_id} deleted. {unlinked_count} records unlinked.',
            'unlinked_records': unlinked_count
        })
    except Exception as e:
        app.logger.error(f"Error deleting purchase: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/inventory-purchases/<int:purchase_id>', methods=['GET'])
@login_required
@role_required(['admin'])
def get_inventory_purchase(purchase_id):
    try:
        conn = get_db()
        cursor = conn.cursor()

        query = '''
            SELECT 
                p.id,
                p.seller_name,
                p.seller_contact,
                p.description,
                p.bill_of_sale_path,
                p.payment_method,
                p.purchase_type,
                p.expense_account_id,
                ea.name AS expense_account_name,
                p.created_at,
                p.updated_at,
                COALESCE(
                    (SELECT amount / 100.0 
                     FROM journal_entries_simple jes
                     WHERE jes.source_type = 'purchase'
                       AND jes.source_id = CAST(p.id AS TEXT)
                     LIMIT 1), 
                    0
                ) as amount_spent
            FROM purchases p
            LEFT JOIN accounts ea ON ea.id = p.expense_account_id
            WHERE p.id = ?
        '''
        cursor.execute(query, (purchase_id,))
        row = cursor.fetchone()
        conn.close()

        if not row:
            return jsonify({'status': 'error', 'error': 'Purchase not found'}), 404

        return jsonify({
            'status': 'success',
            'purchase': {
                'id': row['id'],
                'purchase_date': row['created_at'],
                'seller_name': row['seller_name'] or 'Unknown',
                'seller_contact': row['seller_contact'] or '',
                'amount_spent': float(row['amount_spent'] or 0),
                'description': row['description'] or '',
                'bill_of_sale_path': row['bill_of_sale_path'],
                'payment_method': row['payment_method'] or 'cash',
                'purchase_type': row['purchase_type'] or 'inventory',
                'expense_account_id': row['expense_account_id'],
                'expense_account_name': row['expense_account_name'] or '',
                'created_at': row['created_at']
            }
        })
    except Exception as e:
        app.logger.error(f"Error getting inventory purchase: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/expense-accounts', methods=['GET'])
@login_required
@role_required(['admin'])
def list_expense_accounts():
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('''
            SELECT id, code, name FROM accounts
            WHERE type = 'expense' AND code != '5000'
            ORDER BY code
        ''')
        rows = cursor.fetchall()
        conn.close()
        return jsonify({
            'status': 'success',
            'accounts': [
                {'id': r['id'], 'code': r['code'], 'name': r['name']}
                for r in rows
            ]
        })
    except Exception as e:
        app.logger.error(f"Error listing expense accounts: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/inventory-purchases/<int:purchase_id>', methods=['PUT'])
@login_required
@role_required(['admin'])
def update_inventory_purchase(purchase_id):
    try:
        data = request.get_json()
        if not data:
            return jsonify({'status': 'error', 'error': 'No data provided'}), 400

        conn = get_db()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT id, seller_name, seller_contact, description, payment_method,
                   purchase_type, expense_account_id
            FROM purchases WHERE id = ?
        ''', (purchase_id,))
        purchase = cursor.fetchone()
        if not purchase:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Purchase not found'}), 404

        update_fields = []
        params = []

        if 'seller_name' in data:
            update_fields.append('seller_name = ?')
            params.append((data['seller_name'] or '').strip())
        if 'seller_contact' in data:
            update_fields.append('seller_contact = ?')
            params.append((data['seller_contact'] or '').strip())
        if 'description' in data:
            update_fields.append('description = ?')
            params.append((data['description'] or '').strip())
        if 'expense_account_id' in data:
            new_acct_id = data['expense_account_id']
            cursor.execute('SELECT id, code FROM accounts WHERE id = ?', (new_acct_id,))
            acct_row = cursor.fetchone()
            if not acct_row:
                conn.close()
                return jsonify({'status': 'error', 'error': 'Expense account not found'}), 400
            if acct_row['code'] == '5000':
                conn.close()
                return jsonify({'status': 'error',
                                'error': 'COGS (5000) is posted automatically at sale time; '
                                         'pick another expense account'}), 400
            update_fields.append('expense_account_id = ?')
            params.append(new_acct_id)

        # Allow toggling purchase_type
        purchase_type = (data.get('purchase_type') or purchase['purchase_type'] or 'inventory').lower()
        if purchase_type not in ('inventory', 'expense'):
            conn.close()
            return jsonify({'status': 'error', 'error': 'Invalid purchase_type'}), 400
        if 'purchase_type' in data:
            update_fields.append('purchase_type = ?')
            params.append(purchase_type)

        if update_fields:
            update_fields.append('updated_at = CURRENT_TIMESTAMP')
            params.append(purchase_id)
            cursor.execute(f"UPDATE purchases SET {', '.join(update_fields)} WHERE id = ?", params)

        method = (data.get('payment_method') or purchase['payment_method'] or 'cash').lower()
        if method not in ('cash', 'bank', 'store_credit'):
            conn.close()
            return jsonify({'status': 'error', 'error': 'Invalid payment_method'}), 400

        if purchase_type == 'expense' and method == 'store_credit':
            conn.close()
            return jsonify({'status': 'error',
                            'error': 'Expense purchases cannot be paid with store credit'}), 400

        CREDIT_CODE = {'cash': '1017', 'bank': '1010', 'store_credit': '2015'}
        credit_code = CREDIT_CODE[method]
        cursor.execute('SELECT id FROM accounts WHERE code = ?', (credit_code,))
        credit_row = cursor.fetchone()
        if not credit_row:
            conn.close()
            return jsonify({'status': 'error', 'error': f'Account ({credit_code}) not found'}), 500
        credit_id = credit_row['id']

        # Re-resolve debit side based on (possibly new) purchase_type
        if purchase_type == 'expense':
            cursor.execute('SELECT expense_account_id FROM purchases WHERE id = ?', (purchase_id,))
            row = cursor.fetchone()
            debit_id = row['expense_account_id'] if row else None
            if not debit_id:
                conn.close()
                return jsonify({'status': 'error',
                                'error': 'Expense account not set — use Set Expense Account first'}), 400
        else:
            cursor.execute('SELECT id FROM accounts WHERE code = ?', ('1050',))
            debit_id = cursor.fetchone()['id']

        if ('total_purchase_price' in data or 'payment_method' in data
                or 'expense_account_id' in data or 'purchase_type' in data):
            new_price = float(data['total_purchase_price']) if 'total_purchase_price' in data else None
            if new_price is not None and new_price < 0:
                conn.close()
                return jsonify({'status': 'error', 'error': 'Price cannot be negative'}), 400

            cursor.execute('SELECT seller_name, seller_contact, description FROM purchases WHERE id = ?', (purchase_id,))
            updated_purchase = cursor.fetchone()

            cursor.execute('''
                SELECT id, amount FROM journal_entries_simple 
                WHERE source_type = 'purchase' AND source_id = ?
            ''', (str(purchase_id),))
            entry = cursor.fetchone()

            if entry:
                if new_price is not None:
                    new_amount_cents = int(round(new_price * 100))
                else:
                    new_amount_cents = entry['amount']
                desc = (f"{'Expense' if purchase_type == 'expense' else 'Inventory'} purchase | "
                        f"seller: {updated_purchase['seller_name']} | "
                        f"contact: {updated_purchase['seller_contact'] or ''} | "
                        f"amount: {new_amount_cents / 100.0:.2f} | "
                        f"desc: {updated_purchase['description'] or ''}")
                cursor.execute('''
                    UPDATE journal_entries_simple 
                    SET amount = ?, post_from = ?, post_to = ?, description = ?
                    WHERE id = ?
                ''', (new_amount_cents, credit_id, debit_id, desc, entry['id']))
            elif new_price is not None and new_price > 0:
                new_amount_cents = int(round(new_price * 100))
                desc = (f"{'Expense' if purchase_type == 'expense' else 'Inventory'} purchase | "
                        f"seller: {updated_purchase['seller_name']} | "
                        f"contact: {updated_purchase['seller_contact'] or ''} | "
                        f"amount: {new_price:.2f} | "
                        f"desc: {updated_purchase['description'] or ''}")
                cursor.execute('''
                    INSERT INTO journal_entries_simple (
                        transaction_date, description, source_type, source_id,
                        post_from, post_to, amount
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ''', (
                    datetime.now().strftime('%Y-%m-%d'),
                    desc,
                    'purchase',
                    str(purchase_id),
                    credit_id,
                    debit_id,
                    new_amount_cents
                ))

        if 'payment_method' in data:
            cursor.execute('UPDATE purchases SET payment_method = ? WHERE id = ?', (method, purchase_id))

        conn.commit()

        cursor.execute('''
            SELECT 
                id, seller_name, seller_contact, description, 
                bill_of_sale_path, payment_method, purchase_type,
                expense_account_id,
                created_at, updated_at,
                COALESCE(
                    (SELECT amount / 100.0 
                     FROM journal_entries_simple jes
                     WHERE jes.source_type = 'purchase'
                       AND jes.source_id = CAST(purchases.id AS TEXT)
                     LIMIT 1), 
                    0
                ) as total_purchase_price
            FROM purchases 
            WHERE id = ?
        ''', (purchase_id,))

        updated_purchase = cursor.fetchone()
        conn.close()

        return jsonify({
            'status': 'success',
            'message': 'Purchase updated successfully',
            'purchase': {
                'id': updated_purchase['id'],
                'seller_name': updated_purchase['seller_name'] or '',
                'seller_contact': updated_purchase['seller_contact'] or '',
                'description': updated_purchase['description'] or '',
                'bill_of_sale_path': updated_purchase['bill_of_sale_path'],
                'payment_method': updated_purchase['payment_method'] or 'cash',
                'purchase_type': updated_purchase['purchase_type'] or 'inventory',
                'expense_account_id': updated_purchase['expense_account_id'],
                'total_purchase_price': float(updated_purchase['total_purchase_price'] or 0),
                'created_at': updated_purchase['created_at'],
                'updated_at': updated_purchase['updated_at']
            }
        })

    except Exception as e:
        app.logger.error(f"Error updating purchase: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/inventory-purchases/<int:purchase_id>', methods=['DELETE'])
@login_required
@role_required(['admin'])
def delete_inventory_purchase(purchase_id):
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT id, bill_of_sale_path FROM purchases WHERE id = ?', (purchase_id,))
        purchase = cursor.fetchone()
        if not purchase:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Purchase not found'}), 404

        cursor.execute('''
            DELETE FROM journal_entries_simple 
            WHERE source_type = 'purchase' AND source_id = ?
        ''', (str(purchase_id),))
        simple_deleted = cursor.rowcount

        cursor.execute('''
            SELECT id FROM journal_entries 
            WHERE source_type = 'purchase' AND source_id = ?
        ''', (str(purchase_id),))
        entry = cursor.fetchone()
        
        if entry:
            cursor.execute('DELETE FROM journal_lines WHERE journal_entry_id = ?', (entry['id'],))
            cursor.execute('DELETE FROM journal_entries WHERE id = ?', (entry['id'],))
            legacy_deleted = True
        else:
            legacy_deleted = False

        cursor.execute('''
            UPDATE records 
            SET batch_id = NULL 
            WHERE batch_id = ?
        ''', (purchase_id,))
        unlinked_count = cursor.rowcount

        if purchase['bill_of_sale_path']:
            file_path = os.path.join(os.path.dirname(__file__), 'static', purchase['bill_of_sale_path'].lstrip('/'))
            if os.path.exists(file_path):
                try:
                    os.remove(file_path)
                except Exception as e:
                    app.logger.warning(f"Could not delete bill image file: {e}")

        cursor.execute('DELETE FROM purchases WHERE id = ?', (purchase_id,))
        
        conn.commit()
        conn.close()

        return jsonify({
            'status': 'success',
            'message': f'Purchase #{purchase_id} deleted successfully',
            'details': {
                'purchase_id': purchase_id,
                'unlinked_records': unlinked_count,
                'journal_simple_deleted': simple_deleted > 0,
                'journal_legacy_deleted': legacy_deleted
            }
        })
        
    except Exception as e:
        app.logger.error(f"Error deleting purchase: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


# ==================== END OF INVENTORY PURCHASES ====================

@app.route('/api/accounting/purchase-cost', methods=['GET'])
@login_required
@role_required(['admin'])
def get_purchase_cost():
    """
    Get the purchase cost for a specific batch or record.
    """
    try:
        batch_id = request.args.get('batch_id', type=int)
        record_id = request.args.get('record_id', type=int)
        
        if not batch_id and not record_id:
            return jsonify({'status': 'error', 'error': 'batch_id or record_id required'}), 400
        
        conn = get_db()
        cursor = conn.cursor()
        
        if record_id and not batch_id:
            cursor.execute('SELECT batch_id FROM records WHERE id = ?', (record_id,))
            row = cursor.fetchone()
            if row and row['batch_id']:
                batch_id = row['batch_id']
            else:
                conn.close()
                return jsonify({
                    'status': 'success',
                    'has_purchase_cost': False,
                    'message': 'Record has no batch association'
                })
        
        if not batch_id:
            conn.close()
            return jsonify({
                'status': 'success',
                'has_purchase_cost': False,
                'message': 'No batch found for this record'
            })
        
        cursor.execute('''
            SELECT 
                p.id as purchase_id,
                p.total_purchase_price,
                p.seller_name,
                COUNT(r.id) as record_count,
                COALESCE(SUM(r.store_price), 0) as total_store_price
            FROM purchases p
            LEFT JOIN records r ON r.batch_id = p.id
            WHERE p.id = ?
            GROUP BY p.id
        ''', (batch_id,))
        
        purchase = cursor.fetchone()
        
        if not purchase:
            conn.close()
            return jsonify({
                'status': 'success',
                'has_purchase_cost': False,
                'message': f'Purchase #{batch_id} not found'
            })
        
        total_cost = float(purchase['total_purchase_price'] or 0)
        
        if total_cost == 0:
            cursor.execute('''
                SELECT amount / 100.0 as cost
                FROM journal_entries_simple
                WHERE source_type = 'purchase' AND source_id = ?
            ''', (str(batch_id),))
            legacy = cursor.fetchone()
            if legacy:
                total_cost = float(legacy['cost'] or 0)
        
        record_count = purchase['record_count'] or 0
        avg_cost = total_cost / record_count if record_count > 0 else 0
        
        record_cost = None
        if record_id and total_cost > 0:
            total_store_price = float(purchase['total_store_price'] or 0)
            if total_store_price > 0:
                cursor.execute('SELECT store_price FROM records WHERE id = ?', (record_id,))
                row = cursor.fetchone()
                if row:
                    record_store_price = float(row['store_price'] or 0)
                    record_cost = (record_store_price / total_store_price) * total_cost
        
        conn.close()
        
        return jsonify({
            'status': 'success',
            'has_purchase_cost': total_cost > 0,
            'batch_id': batch_id,
            'seller_name': purchase['seller_name'],
            'total_cost': total_cost,
            'record_count': record_count,
            'avg_cost_per_record': avg_cost,
            'total_store_price': float(purchase['total_store_price'] or 0),
            'record_cost': record_cost,
            'source': 'purchases.total_purchase_price' if purchase['total_purchase_price'] else 'journal_entries_simple'
        })
        
    except Exception as e:
        app.logger.error(f"Error getting purchase cost: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/inventory-purchases/upload-bill', methods=['POST'])
@login_required
@role_required(['admin'])
def upload_bill_of_sale():
    """Upload a bill of sale image for an inventory purchase"""
    try:
        app.logger.info(f"Files in request: {request.files}")
        app.logger.info(f"Form data: {request.form}")
        
        if 'bill_image' not in request.files:
            app.logger.error("No 'bill_image' in request.files")
            return jsonify({'status': 'error', 'error': 'No image file provided'}), 400
        
        file = request.files['bill_image']
        
        if file.filename == '':
            app.logger.error("Empty filename")
            return jsonify({'status': 'error', 'error': 'No file selected'}), 400
        
        allowed_extensions = {'png', 'jpg', 'jpeg', 'gif', 'webp', 'pdf'}
        file_ext = file.filename.rsplit('.', 1)[1].lower() if '.' in file.filename else ''
        
        if file_ext not in allowed_extensions:
            return jsonify({'status': 'error', 'error': f'File type not allowed. Allowed: {", ".join(allowed_extensions)}'}), 400
        
        import uuid
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        unique_id = uuid.uuid4().hex[:8]
        filename = f"bill_{timestamp}_{unique_id}.{file_ext}"
        
        os.makedirs(BILLS_UPLOAD_FOLDER, exist_ok=True)
        
        filepath = os.path.join(BILLS_UPLOAD_FOLDER, filename)
        file.save(filepath)
        
        file_url = f"/static/uploads/bills/{filename}"
        app.logger.info(f"File saved to: {filepath}")
        
        return jsonify({
            'status': 'success',
            'message': 'Bill of sale uploaded successfully',
            'file_path': file_url,
            'filename': filename
        }), 200
        
    except Exception as e:
        app.logger.error(f"Error uploading bill of sale: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/records/<int:record_id>', methods=['PUT'])
def update_record(record_id):
    data = request.get_json()
    if not data:
        return jsonify({'status': 'error', 'error': 'No data provided'}), 400

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT id FROM records WHERE id = ?', (record_id,))
    if not cursor.fetchone():
        conn.close()
        return jsonify({'status': 'error', 'error': 'Record not found'}), 404

    update_fields = []
    update_values = []

    allowed_fields = [
        'artist', 'title', 'barcode', 'image_url', 'catalog_number',
        'condition_sleeve_id', 'condition_disc_id', 'store_price',
        'consignor_id', 'commission_rate', 'status_id', 'notes',
        'discogs_genre_raw', 'date_sold', 'last_seen',
        'format_id', 'location_id', 'location_index', 'missing'
    ]

    # ✅ presence check on allowed_fields so {"store_price": null} clears the price
    for key in allowed_fields:
        if key not in data:
            continue

        value = data[key]

        # ✅ type coercion that preserves null/empty as NULL
        if key in ('store_price', 'commission_rate'):
            value = None if value in (None, '') else float(value)
        elif key in (
            'condition_sleeve_id', 'condition_disc_id',
            'consignor_id', 'status_id', 'format_id',
            'location_id', 'location_index'
        ):
            value = None if value in (None, '', 'none') else int(value)
        elif key == 'missing':
            value = None if value in (None, '') else int(bool(value))
        # text fields (artist, title, barcode, image_url, catalog_number,
        # notes, discogs_genre_raw, date_sold, last_seen) pass through as-is

        update_fields.append(f"{key} = ?")
        update_values.append(value)

    if not update_fields:
        conn.close()
        return jsonify({'status': 'error', 'error': 'No fields to update'}), 400

    update_values.append(record_id)
    try:
        cursor.execute(f"UPDATE records SET {', '.join(update_fields)} WHERE id = ?", update_values)
        conn.commit()
    except Exception as e:
        conn.rollback()
        conn.close()
        return jsonify({'status': 'error', 'error': f"Database error: {str(e)}"}), 500

    conn.close()
    return jsonify({'status': 'success', 'message': 'Record updated'})

@app.route('/records/<int:record_id>', methods=['DELETE'])
def delete_record(record_id):
    """Delete a record by ID. Returns 404 if not found, otherwise
    returns the deleted record's id and its artist/title so the client
    can show a specific confirmation.
    """
    try:
        conn = get_db()
        cursor = conn.cursor()

        cursor.execute(
            'SELECT id, artist, title FROM records WHERE id = ?',
            (record_id,)
        )
        record = cursor.fetchone()

        if not record:
            conn.close()
            return jsonify({
                'status': 'error',
                'error': f'Record #{record_id} not found'
            }), 404

        cursor.execute('DELETE FROM records WHERE id = ?', (record_id,))
        conn.commit()
        conn.close()

        return jsonify({
            'status': 'success',
            'message': f'Record #{record_id} deleted',
            'deleted_id': record['id'],
            'artist': record['artist'],
            'title': record['title']
        })

    except Exception as e:
        app.logger.error(f"Error deleting record {record_id}: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/records/search', methods=['GET'])
def search_records():
    query = request.args.get('q', '').strip()
    if not query:
        return jsonify({'status': 'error', 'error': 'Search query required'}), 400
    
    conn = get_db()
    cursor = conn.cursor()
    
    is_numeric = query.isdigit()
    
    if is_numeric:
        id_value = int(query)
        
        cursor.execute('''
            SELECT r.*, s.status_name, cs.condition_name as sleeve_condition_name, cd.condition_name as disc_condition_name,
            f.name as format_name,
            l.name as location_name
            FROM records r
            LEFT JOIN d_status s ON r.status_id = s.id
            LEFT JOIN d_condition cs ON r.condition_sleeve_id = cs.id
            LEFT JOIN d_condition cd ON r.condition_disc_id = cd.id
            LEFT JOIN formats f ON r.format_id = f.id
            LEFT JOIN locations l ON r.location_id = l.id
            WHERE r.id = ? OR r.barcode = ?
            ORDER BY 
                CASE 
                    WHEN r.id = ? THEN 1
                    WHEN r.barcode = ? THEN 2
                    ELSE 3
                END,
                r.created_at DESC
        ''', (id_value, query, id_value, query))
        
    else:
        search_term = f'%{query}%'
        
        cursor.execute('''
            SELECT r.*, s.status_name, cs.condition_name as sleeve_condition_name, cd.condition_name as disc_condition_name,
            f.name as format_name,
            l.name as location_name
            FROM records r
            LEFT JOIN d_status s ON r.status_id = s.id
            LEFT JOIN d_condition cs ON r.condition_sleeve_id = cs.id
            LEFT JOIN d_condition cd ON r.condition_disc_id = cd.id
            LEFT JOIN formats f ON r.format_id = f.id
            LEFT JOIN locations l ON r.location_id = l.id
            WHERE r.artist LIKE ? OR r.title LIKE ? OR r.catalog_number LIKE ?
            ORDER BY r.created_at DESC
        ''', (search_term, search_term, search_term))
    
    records = cursor.fetchall()
    conn.close()
    
    records_list = []
    for record in records:
        record_dict = dict(record)
        if record_dict.get('sleeve_condition_name'):
            record_dict['condition'] = record_dict['sleeve_condition_name']
        records_list.append(record_dict)
    
    return jsonify({
        'status': 'success', 
        'records': records_list, 
        'count': len(records_list)
    })



@app.route('/records/count', methods=['GET'])
def get_records_count():
    """Get count of records. Can optionally filter by status_id."""
    conn = get_db()
    cursor = conn.cursor()
    
    status_id = request.args.get('status_id', type=int)
    
    if status_id is not None:
        cursor.execute('SELECT COUNT(*) as count FROM records WHERE status_id = ?', (status_id,))
    else:
        cursor.execute('SELECT COUNT(*) as count FROM records')
    
    result = cursor.fetchone()
    conn.close()
    return jsonify({'status': 'success', 'count': result['count']})



@app.route('/records/update-status', methods=['POST'])
def update_records_status():
    data = request.get_json()
    if not data or 'record_ids' not in data or 'status_id' not in data:
        return jsonify({'status': 'error', 'error': 'record_ids and status_id required'}), 400
    record_ids = data['record_ids']
    status_id = data['status_id']
    if not isinstance(record_ids, list):
        return jsonify({'status': 'error', 'error': 'record_ids must be a list'}), 400
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT id FROM d_status WHERE id = ?', (status_id,))
    if not cursor.fetchone():
        conn.close()
        return jsonify({'status': 'error', 'error': 'Invalid status ID'}), 400
    placeholders = ','.join('?' for _ in record_ids)
    cursor.execute(f'UPDATE records SET status_id = ? WHERE id IN ({placeholders})', [status_id] + record_ids)
    updated_count = cursor.rowcount
    conn.commit()
    conn.close()
    return jsonify({'status': 'success', 'message': f'Updated status for {updated_count} records', 'updated_count': updated_count, 'status_id': status_id})


@app.route('/records/user/<int:user_id>', methods=['GET'])
def get_user_records(user_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT r.*, s.status_name, cs.condition_name as sleeve_condition_name, cd.condition_name as disc_condition_name
        FROM records r
        LEFT JOIN d_status s ON r.status_id = s.id
        LEFT JOIN d_condition cs ON r.condition_sleeve_id = cs.id
        LEFT JOIN d_condition cd ON r.condition_disc_id = cd.id
        WHERE r.consignor_id = ?
        ORDER BY r.artist, r.title
    ''', (user_id,))
    records = cursor.fetchall()
    conn.close()
    records_list = []
    for record in records:
        record_dict = dict(record)
        if record_dict.get('sleeve_condition_name'):
            record_dict['condition'] = record_dict['sleeve_condition_name']
        records_list.append(record_dict)
    return jsonify({'status': 'success', 'records': records_list})


@app.route('/api/consignor/summary', methods=['GET'])
@login_required
@role_required(['consignor'])
def consignor_summary():
    """
    Return a consignor's full overview:
      - on_consignment: count, value, and list of active records
      - sold: count, gross, commission, and list of sold records
      - payouts: paid total, owed, last payout date, and payout list

    Auth: session-based (Flask session cookie), gated to role='consignor'.
    Payouts are read from journal_entries_simple where
    source_type='consignor_payout' and source_id=str(consignor_id).
    """
    try:
        consignor_id = session['user_id']
        conn = get_db()
        cursor = conn.cursor()

        # All records for this consignor, with status + sleeve condition
        cursor.execute('''
            SELECT r.id, r.artist, r.title, r.catalog_number, r.store_price,
                   r.commission_rate, r.status_id, r.date_sold, r.created_at,
                   s.status_name, cs.condition_name AS condition_name
            FROM records r
            LEFT JOIN d_status s  ON r.status_id = s.id
            LEFT JOIN d_condition cs ON r.condition_sleeve_id = cs.id
            WHERE r.consignor_id = ?
            ORDER BY r.created_at DESC
        ''', (consignor_id,))
        rows = [dict(r) for r in cursor.fetchall()]

        SOLD_STATUSES = {'sold', 'sold_on_discogs', 'Sold Online'}
        active_records, sold_records = [], []
        active_value_cents = sold_gross_cents = sold_commission_cents = 0

        for r in rows:
            price_cents = int(round((r.get('store_price') or 0) * 100))
            rate = float(r.get('commission_rate') or 0.0)
            commission_cents = int(round(price_cents * rate))
            status = (r.get('status_name') or '').strip()

            if status == 'active':
                active_records.append({
                    'id': r['id'],
                    'artist': r['artist'],
                    'title': r['title'],
                    'catalog_number': r['catalog_number'],
                    'condition': r.get('condition_name'),
                    'store_price_cents': price_cents,
                    'commission_rate': r.get('commission_rate')
                })
                active_value_cents += price_cents
            elif status in SOLD_STATUSES:
                sold_records.append({
                    'id': r['id'],
                    'artist': r['artist'],
                    'title': r['title'],
                    'date_sold': r.get('date_sold'),
                    'status_name': status,
                    'store_price_cents': price_cents,
                    'commission_cents': commission_cents,
                    'commission_rate': r.get('commission_rate')
                })
                sold_gross_cents += price_cents
                sold_commission_cents += commission_cents

        # Payouts already made to this consignor
        cursor.execute('''
            SELECT id, transaction_date, description, amount
            FROM journal_entries_simple
            WHERE source_type = 'consignor_payout'
              AND source_id   = ?
            ORDER BY transaction_date DESC, id DESC
        ''', (str(consignor_id),))
        payout_rows = [dict(p) for p in cursor.fetchall()]
        paid_cents = sum(int(round((p.get('amount') or 0))) for p in payout_rows)
        last_payout_date = payout_rows[0]['transaction_date'] if payout_rows else None

        conn.close()

        return jsonify({
            'status': 'success',
            'on_consignment': {
                'count': len(active_records),
                'value_cents': active_value_cents,
                'records': active_records
            },
            'sold': {
                'count': len(sold_records),
                'gross_cents': sold_gross_cents,
                'commission_cents': sold_commission_cents,
                'records': sold_records
            },
            'payouts': {
                'paid_cents': paid_cents,
                'owed_cents': max(0, sold_commission_cents - paid_cents),
                'last_payout_date': last_payout_date,
                'records': [
                    {
                        'id': p['id'],
                        'transaction_date': p['transaction_date'],
                        'description': p['description'],
                        'amount_cents': int(round((p.get('amount') or 0)))
                    } for p in payout_rows
                ]
            }
        })

    except Exception as e:
        app.logger.error(f"Consignor summary error: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500


# ==================== CONDITIONS ENDPOINTS ====================

@app.route('/api/conditions', methods=['GET'])
def get_conditions():
    try:
        user_role = request.args.get('role', session.get('role', 'admin'))
        conn = get_db()
        cursor = conn.cursor()
        if user_role == 'consignor':
            cursor.execute('SELECT id, condition_name, display_name, abbreviation, description, quality_index FROM d_condition WHERE is_consignor_allowed = 1 ORDER BY quality_index')
        else:
            cursor.execute('SELECT id, condition_name, display_name, abbreviation, description, quality_index FROM d_condition ORDER BY quality_index')
        conditions = cursor.fetchall()
        conn.close()
        return jsonify({'status': 'success', 'conditions': [dict(c) for c in conditions]})
    except Exception as e:
        return jsonify({'status': 'error', 'error': str(e)}), 500



# ==================== CONFIG ENDPOINTS ====================

@app.route('/config', methods=['GET'])
def get_all_config():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT config_key, config_value, description FROM app_config ORDER BY config_key')
    configs = cursor.fetchall()
    conn.close()
    config_dict = {row['config_key']: {'value': row['config_value'], 'description': row['description']} for row in configs}
    return jsonify({'status': 'success', 'configs': config_dict})


@app.route('/config/<config_key>', methods=['GET'])
def get_config(config_key):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT config_value FROM app_config WHERE config_key = ?', (config_key,))
    result = cursor.fetchone()
    conn.close()
    if result:
        return jsonify({'status': 'success', 'config_value': result['config_value']})
    else:
        return jsonify({'status': 'success', 'config_value': None})


@app.route('/config/<config_key>', methods=['PUT'])
def update_config(config_key):
    data = request.get_json()
    if not data or 'config_value' not in data:
        return jsonify({'status': 'error', 'error': 'config_value required'}), 400
    config_value = data['config_value']
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT config_key FROM app_config WHERE config_key = ?', (config_key,))
    if cursor.fetchone():
        cursor.execute('UPDATE app_config SET config_value = ? WHERE config_key = ?', (config_value, config_key))
    else:
        cursor.execute('INSERT INTO app_config (config_key, config_value) VALUES (?, ?)', (config_key, config_value))
    conn.commit()
    conn.close()
    return jsonify({'status': 'success', 'message': 'Config updated'})


# ==================== STATUS ENDPOINTS ====================

@app.route('/statuses', methods=['GET'])
def get_statuses():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT id, status_name, description FROM d_status ORDER BY id')
    statuses = cursor.fetchall()
    conn.close()
    return jsonify({'status': 'success', 'count': len(statuses), 'statuses': [dict(s) for s in statuses]})



@app.route('/api/genres', methods=['GET'])
def get_genres():
    """Get all genres from the genres table"""
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT id, name FROM genres ORDER BY name')
    genres = cursor.fetchall()
    conn.close()
    return jsonify({'status': 'success', 'genres': [dict(g) for g in genres]})

@app.route('/api/discogs/search', methods=['GET'])
def discogs_search_proxy():
    search_term = request.args.get('q', '')
    format_filter = request.args.get('format', 'all')
    
    if not search_term:
        return jsonify({'status': 'error', 'error': 'Search term required'}), 400
    
    TOKEN = os.environ.get('DISCOGS_USER_TOKEN')
    if not TOKEN:
        return jsonify({'status': 'error', 'error': 'Discogs token not configured'}), 500
    
    headers = {
        'Authorization': f'Discogs token={TOKEN}',
        'User-Agent': 'PigStyleMusic/1.0'
    }
    
    format_map = {
        'vinyl': 'Vinyl',
        'cd': 'CD',
        'tape': 'Cassette',
        'cassette': 'Cassette',
        'shellac': 'Shellac',
        '8-track': '8-Track Cartridge',
        '8 track': '8-Track Cartridge',
        '8track': '8-Track Cartridge',
        'flexi': 'Flexi-disc',
        'flexi-disc': 'Flexi-disc'
    }
    
    params = {'q': search_term, 'type': 'release', 'per_page': 20}
    
    if format_filter in format_map:
        params['format'] = format_map[format_filter]
    
    response = requests.get(
        'https://api.discogs.com/database/search',
        headers=headers,
        params=params
    )
    
    if response.status_code != 200:
        return jsonify({'status': 'error', 'error': 'Discogs search failed'}), response.status_code
    
    data = response.json()
    results = []
    
    for item in data.get('results', []):
        artist = item.get('artist', '')
        title = item.get('title', '')
        
        if not artist or artist == 'Unknown':
            if title and ' - ' in title:
                parts = title.split(' - ', 1)
                artist = parts[0].strip()
                title = parts[1].strip() if len(parts) > 1 else title
                print(f"Extracted artist '{artist}' from title")
        
        if isinstance(artist, list):
            artist = artist[0] if artist else 'Unknown'
        
        if not artist or artist == 'Unknown':
            artist = 'Unknown Artist'
        
        genre_list = item.get('genre', [])
        raw_genre = ', '.join(genre_list) if genre_list else ''
        
        format_list = item.get('format', [])
        format_str = format_list[0] if format_list else ''

        # Normalize barcode: Discogs returns a list of strings, sometimes with
        # hyphens/spaces. Produce a digits-only string, zero-padded to 12 if
        # it's 11 digits (UPC-A leading zero dropped). Empty string if none.
        barcode_raw = item.get('barcode')
        if isinstance(barcode_raw, list):
            barcode_raw = barcode_raw[0] if barcode_raw else ''
        barcode_digits = ''.join(ch for ch in str(barcode_raw or '') if ch.isdigit())
        if barcode_digits and len(barcode_digits) == 11:
            barcode_digits = '0' + barcode_digits

        results.append({
            'artist': artist,
            'title': title,
            'year': item.get('year'),
            'genre_raw': raw_genre,
            'format': format_str,
            'formats': format_list,
            'country': item.get('country'),
            'image_url': item.get('thumb', ''),
            'catalog_number': item.get('catno', ''),
            'discogs_id': item.get('id'),
            'barcode': barcode_digits
        })
    
    return jsonify({'status': 'success', 'results': results, 'count': len(results)})


# ==================== COMMISSION RATE ENDPOINT ====================

@app.route('/commission-rate', methods=['GET'])
def get_commission_rate_simple():
    return jsonify({'commission_rate': 25.0, 'commission_rate_percent': '25.0%', 'store_fill_percentage': 75.0, 'total_inventory': 5000, 'store_capacity': 10000, 'message': 'This is a test endpoint with default values'})


@app.route('/api/commission-rate', methods=['GET'])
def get_commission_rate():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT config_key, config_value FROM app_config WHERE config_key IN ('STORE_CAPACITY', 'COMMISSION_MAX_CAPACITY', 'COMMISSION_MIN_CAPACITY', 'COMMISSION_MAX_RATE', 'COMMISSION_MIN_RATE')")
    config = {row[0]: float(row[1]) for row in cursor.fetchall()}
    cursor.execute("SELECT COUNT(*) FROM records WHERE status_id IN (1, 2)")
    total_inventory = cursor.fetchone()[0]
    conn.close()
    fill_percentage = (total_inventory / config['STORE_CAPACITY']) * 100
    if fill_percentage <= config['COMMISSION_MIN_CAPACITY']:
        rate = config['COMMISSION_MIN_RATE']
    elif fill_percentage >= config['COMMISSION_MAX_CAPACITY']:
        rate = config['COMMISSION_MAX_RATE']
    else:
        ratio = (fill_percentage - config['COMMISSION_MIN_CAPACITY']) / (config['COMMISSION_MAX_CAPACITY'] - config['COMMISSION_MIN_CAPACITY'])
        rate = config['COMMISSION_MIN_RATE'] + (config['COMMISSION_MAX_RATE'] - config['COMMISSION_MIN_RATE']) * ratio
    return jsonify({'commission_rate': round(rate, 1), 'commission_rate_percent': f"{round(rate, 1)}%", 'store_fill_percentage': round(fill_percentage, 1), 'total_inventory': total_inventory, 'store_capacity': config['STORE_CAPACITY']})



# ==================== STATS ENDPOINTS ====================

@app.route('/stats', methods=['GET'])
def get_stats():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT COUNT(*) as records_count FROM records')
    records_count = cursor.fetchone()['records_count']
    cursor.execute('SELECT COUNT(*) as users_count FROM users')
    users_count = cursor.fetchone()['users_count']
    cursor.execute('SELECT COUNT(*) as votes_count FROM votes')
    votes_count = cursor.fetchone()['votes_count']
    cursor.execute('SELECT MAX(created_at) as latest_record FROM records')
    latest_record = cursor.fetchone()['latest_record']
    conn.close()
    return jsonify({'status': 'success', 'records_count': records_count, 'users_count': users_count, 'votes_count': votes_count, 'latest_record': latest_record, 'db_path': 'API-based'})



# ==================== HEALTH CHECK ====================

@app.route('/health', methods=['GET'])
def health_check():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT 1')
    cursor.fetchone()
    conn.close()
    return jsonify({'status': 'healthy', 'timestamp': datetime.now().isoformat(), 'database': 'connected', 'service': 'PigStyle API'})


# ==================== ACCESSORIES (MERCHANDISE) ENDPOINTS ====================

@app.route('/accessories', methods=['GET'])
def get_all_accessories():
    """Get all active accessories"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT 
                id,
                title,
                description,
                price as store_price,
                image_url,
                bar_code,
                status_id,
                created_at,
                updated_at
            FROM accessories
            WHERE status_id = 1
            ORDER BY created_at DESC
        ''')
        
        accessories = cursor.fetchall()
        conn.close()
        
        accessories_list = []
        for acc in accessories:
            accessories_list.append({
                'id': acc['id'],
                'title': acc['title'],
                'description': acc['description'],
                'store_price': float(acc['store_price']),
                'image_url': acc['image_url'],
                'bar_code': acc['bar_code'],
                'status_id': acc['status_id'],
                'created_at': acc['created_at'],
                'updated_at': acc['updated_at']
            })
        
        return jsonify({
            'status': 'success',
            'accessories': accessories_list,
            'count': len(accessories_list)
        })
        
    except Exception as e:
        app.logger.error(f"Error getting accessories: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/accessories', methods=['POST'])
@login_required
@role_required(['admin'])
def create_accessory():
    """Create a new accessory/merchandise item"""
    try:
        data = request.get_json()
        
        required_fields = ['title', 'price']
        for field in required_fields:
            if field not in data:
                return jsonify({'status': 'error', 'error': f'{field} is required'}), 400
        
        title = data['title'].strip()
        description = data.get('description', '').strip()
        price = float(data['price'])
        image_url = data.get('image_url', '').strip()
        
        if not title:
            return jsonify({'status': 'error', 'error': 'Title cannot be empty'}), 400
        
        if price <= 0:
            return jsonify({'status': 'error', 'error': 'Price must be greater than 0'}), 400
        
        import random
        import string
        prefix = 'ACC'
        random_part = ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
        bar_code = f"{prefix}{random_part}"
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            INSERT INTO accessories (title, description, price, image_url, bar_code, status_id)
            VALUES (?, ?, ?, ?, ?, 1)
        ''', (title, description, price, image_url, bar_code))
        
        accessory_id = cursor.lastrowid
        conn.commit()
        
        cursor.execute('''
            SELECT id, title, description, price as store_price, image_url, bar_code, status_id
            FROM accessories WHERE id = ?
        ''', (accessory_id,))
        
        new_accessory = cursor.fetchone()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'message': 'Accessory created successfully',
            'accessory': {
                'id': new_accessory['id'],
                'title': new_accessory['title'],
                'description': new_accessory['description'],
                'store_price': float(new_accessory['store_price']),
                'image_url': new_accessory['image_url'],
                'bar_code': new_accessory['bar_code'],
                'status_id': new_accessory['status_id']
            }
        }), 201
        
    except Exception as e:
        app.logger.error(f"Error creating accessory: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/accessories/upload-image', methods=['POST'])
@login_required
@role_required(['admin'])
def upload_accessory_image():
    """Upload an image for an accessory"""
    try:
        if 'image' not in request.files:
            return jsonify({'status': 'error', 'error': 'No image file provided'}), 400
        
        file = request.files['image']
        
        if file.filename == '':
            return jsonify({'status': 'error', 'error': 'No file selected'}), 400
        
        if not allowed_file(file.filename):
            return jsonify({'status': 'error', 'error': f'File type not allowed. Allowed types: {", ".join(ALLOWED_EXTENSIONS)}'}), 400
        
        original_filename = secure_filename(file.filename)
        ext = original_filename.rsplit('.', 1)[1].lower()
        unique_filename = f"{uuid.uuid4().hex}_{original_filename}"
        
        filepath = os.path.join(UPLOAD_FOLDER, unique_filename)
        file.save(filepath)
        
        image_url = f"/static/images/misc/{unique_filename}"
        
        accessory_id = request.form.get('accessory_id')
        if accessory_id:
            conn = get_db()
            cursor = conn.cursor()
            cursor.execute('UPDATE accessories SET image_url = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?', (image_url, accessory_id))
            conn.commit()
            conn.close()
        
        return jsonify({'status': 'success', 'message': 'Image uploaded successfully', 'image_url': image_url, 'filename': unique_filename}), 200
        
    except Exception as e:
        app.logger.error(f"Error uploading image: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/accessories/<int:accessory_id>', methods=['GET'])
def get_accessory(accessory_id):
    """Get a single accessory by ID"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT id, title, description, price as store_price, image_url, bar_code, status_id FROM accessories WHERE id = ?', (accessory_id,))
        accessory = cursor.fetchone()
        conn.close()
        
        if not accessory:
            return jsonify({'status': 'error', 'error': 'Accessory not found'}), 404
        
        return jsonify({
            'status': 'success',
            'accessory': {
                'id': accessory['id'],
                'title': accessory['title'],
                'description': accessory['description'],
                'store_price': float(accessory['store_price']),
                'image_url': accessory['image_url'],
                'bar_code': accessory['bar_code'],
                'status_id': accessory['status_id']
            }
        })
        
    except Exception as e:
        app.logger.error(f"Error getting accessory: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/accessories/<int:accessory_id>', methods=['PUT'])
@login_required
@role_required(['admin'])
def update_accessory(accessory_id):
    """Update an existing accessory"""
    try:
        data = request.get_json()
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT id FROM accessories WHERE id = ?', (accessory_id,))
        if not cursor.fetchone():
            conn.close()
            return jsonify({'status': 'error', 'error': 'Accessory not found'}), 404
        
        update_fields = []
        update_values = []
        
        if 'title' in data:
            update_fields.append('title = ?')
            update_values.append(data['title'].strip())
        
        if 'description' in data:
            update_fields.append('description = ?')
            update_values.append(data['description'].strip())
        
        if 'price' in data:
            price = float(data['price'])
            if price <= 0:
                conn.close()
                return jsonify({'status': 'error', 'error': 'Price must be greater than 0'}), 400
            update_fields.append('price = ?')
            update_values.append(price)
        
        if 'image_url' in data:
            update_fields.append('image_url = ?')
            update_values.append(data['image_url'].strip())
        
        if 'status_id' in data:
            update_fields.append('status_id = ?')
            update_values.append(int(data['status_id']))
        
        if not update_fields:
            conn.close()
            return jsonify({'status': 'error', 'error': 'No valid fields to update'}), 400
        
        update_fields.append('updated_at = CURRENT_TIMESTAMP')
        update_values.append(accessory_id)
        
        cursor.execute(f"UPDATE accessories SET {', '.join(update_fields)} WHERE id = ?", update_values)
        conn.commit()
        conn.close()
        
        return jsonify({'status': 'success', 'message': 'Accessory updated successfully'})
        
    except Exception as e:
        app.logger.error(f"Error updating accessory: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/accessories/<int:accessory_id>', methods=['DELETE'])
@login_required
@role_required(['admin'])
def delete_accessory(accessory_id):
    """Soft delete an accessory (set status_id to 0)"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT id, title, image_url FROM accessories WHERE id = ?', (accessory_id,))
        accessory = cursor.fetchone()
        
        if not accessory:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Accessory not found'}), 404
        
        if accessory['image_url']:
            image_path = os.path.join(os.path.dirname(__file__), 'static', accessory['image_url'].lstrip('/'))
            if os.path.exists(image_path):
                try:
                    os.remove(image_path)
                except:
                    pass
        
        cursor.execute('UPDATE accessories SET status_id = 0, updated_at = CURRENT_TIMESTAMP WHERE id = ?', (accessory_id,))
        conn.commit()
        conn.close()
        
        return jsonify({'status': 'success', 'message': f'Accessory "{accessory["title"]}" has been deleted'})
        
    except Exception as e:
        app.logger.error(f"Error deleting accessory: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500




@app.route('/accessories/search', methods=['GET'])
def search_accessories():
    """Search accessories by title or description"""
    try:
        query = request.args.get('q', '').strip()
        
        if not query:
            return jsonify({'status': 'error', 'error': 'Search query required'}), 400
        
        conn = get_db()
        cursor = conn.cursor()
        
        search_term = f'%{query}%'
        
        cursor.execute('''
            SELECT id, title, description, price as store_price, image_url, bar_code, status_id
            FROM accessories
            WHERE (title LIKE ? OR description LIKE ?) AND status_id = 1
            ORDER BY title
        ''', (search_term, search_term))
        
        accessories = cursor.fetchall()
        conn.close()
        
        accessories_list = []
        for acc in accessories:
            accessories_list.append({
                'id': acc['id'],
                'title': acc['title'],
                'description': acc['description'],
                'store_price': float(acc['store_price']),
                'image_url': acc['image_url'],
                'bar_code': acc['bar_code'],
                'status_id': acc['status_id']
            })
        
        return jsonify({'status': 'success', 'accessories': accessories_list, 'count': len(accessories_list)})
        
    except Exception as e:
        app.logger.error(f"Error searching accessories: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/accessories/regenerate-barcode/<int:accessory_id>', methods=['POST'])
@login_required
@role_required(['admin'])
def regenerate_accessory_barcode(accessory_id):
    """Regenerate barcode for an accessory"""
    try:
        import random
        import string
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT id FROM accessories WHERE id = ?', (accessory_id,))
        if not cursor.fetchone():
            conn.close()
            return jsonify({'status': 'error', 'error': 'Accessory not found'}), 404
        
        prefix = 'ACC'
        random_part = ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
        new_barcode = f"{prefix}{random_part}"
        
        cursor.execute('UPDATE accessories SET bar_code = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?', (new_barcode, accessory_id))
        conn.commit()
        conn.close()
        
        return jsonify({'status': 'success', 'message': 'Barcode regenerated successfully', 'new_barcode': new_barcode})
        
    except Exception as e:
        app.logger.error(f"Error regenerating barcode: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/merchandise')
def merchandise_page():
    """Serve the merchandise store page"""
    return send_from_directory('static', 'accessories.html')


@app.route('/api/feedback', methods=['POST'])
def submit_feedback():
    """Submit feedback from the connect page"""
    try:
        data = request.get_json()
        
        if not data:
            return jsonify({'status': 'error', 'error': 'No data provided'}), 400
        
        content = data.get('content', '').strip()
        contact_info = data.get('contact_info', '').strip()
        name = data.get('name', '').strip()
        
        if not content:
            return jsonify({'status': 'error', 'error': 'Feedback content is required'}), 400
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            INSERT INTO feedback (content, contact_info, name, notified)
            VALUES (?, ?, ?, 0)
        ''', (content, contact_info, name))
        
        feedback_id = cursor.lastrowid
        conn.commit()
        conn.close()
        
        app.logger.info(f"Feedback submitted: ID={feedback_id}, Name={name}")
        
        return jsonify({
            'status': 'success',
            'message': 'Feedback submitted successfully',
            'feedback_id': feedback_id
        }), 201
        
    except Exception as e:
        app.logger.error(f"Error submitting feedback: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/record-orders/unread-count', methods=['GET'])
@login_required
@role_required(['admin'])
def get_record_orders_unread_count():
    """Get count of unread record orders (notified = 0)"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT COUNT(*) as count 
            FROM record_orders 
            WHERE notified = 0 OR notified IS NULL
        ''')
        
        result = cursor.fetchone()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'count': result['count'] if result else 0
        })
        
    except Exception as e:
        app.logger.error(f"Error getting unread record orders count: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/feedback', methods=['GET'])
@login_required
@role_required(['admin'])
def get_feedback():
    """Get all feedback submissions (admin only)"""
    try:
        status_filter = request.args.get('status', 'all')
        
        conn = get_db()
        cursor = conn.cursor()
        
        if status_filter == 'all':
            cursor.execute('SELECT * FROM feedback ORDER BY created_at DESC')
        else:
            cursor.execute('SELECT * FROM feedback WHERE status = ? ORDER BY created_at DESC', (status_filter,))
        
        feedback_list = cursor.fetchall()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'feedback': [dict(f) for f in feedback_list],
            'count': len(feedback_list)
        })
        
    except Exception as e:
        app.logger.error(f"Error getting feedback: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500




@app.route('/api/feedback/<int:feedback_id>/status', methods=['PUT'])
@login_required
@role_required(['admin'])
def update_feedback_status(feedback_id):
    """Update feedback status (admin only)"""
    try:
        data = request.get_json()
        new_status = data.get('status')
        
        if not new_status:
            return jsonify({'status': 'error', 'error': 'Status required'}), 400
        
        valid_statuses = ['new', 'read', 'responded', 'archived']
        if new_status not in valid_statuses:
            return jsonify({'status': 'error', 'error': f'Invalid status. Must be one of: {valid_statuses}'}), 400
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('UPDATE feedback SET status = ? WHERE id = ?', (new_status, feedback_id))
        
        if cursor.rowcount == 0:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Feedback not found'}), 404
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'message': f'Feedback #{feedback_id} status updated to {new_status}'
        })
        
    except Exception as e:
        app.logger.error(f"Error updating feedback status: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500
 
 
 
 
# ==================== STICKY NOTES ENDPOINTS ====================

@app.route('/api/sticky-notes', methods=['GET'])
def get_sticky_notes():
    """Get all sticky notes"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT id, note_text, position, is_active, created_at, updated_at
            FROM sticky_notes
            ORDER BY position ASC, created_at ASC
        ''')
        
        notes = cursor.fetchall()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'notes': [dict(note) for note in notes]
        })
        
    except Exception as e:
        app.logger.error(f"Error getting sticky notes: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/sticky-notes', methods=['POST'])
@login_required
@role_required(['admin'])
def create_sticky_note():
    """Create a new sticky note"""
    try:
        data = request.get_json()
        
        if not data:
            return jsonify({'status': 'error', 'error': 'No data provided'}), 400
        
        note_text = data.get('note_text', '').strip()
        position = data.get('position')
        is_active = data.get('is_active', True)
        
        if not note_text:
            return jsonify({'status': 'error', 'error': 'Note text is required'}), 400
        
        if len(note_text) > 200:
            return jsonify({'status': 'error', 'error': 'Note text must be 200 characters or less'}), 400
        
        conn = get_db()
        cursor = conn.cursor()
        
        if position is not None:
            cursor.execute('''
                UPDATE sticky_notes 
                SET position = position + 1 
                WHERE position >= ? AND position IS NOT NULL
            ''', (position,))
        
        cursor.execute('''
            INSERT INTO sticky_notes (note_text, position, is_active)
            VALUES (?, ?, ?)
        ''', (note_text, position if position is not None else None, 1 if is_active else 0))
        
        note_id = cursor.lastrowid
        conn.commit()
        
        cursor.execute('SELECT id, note_text, position, is_active, created_at, updated_at FROM sticky_notes WHERE id = ?', (note_id,))
        note = cursor.fetchone()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'message': 'Sticky note created successfully',
            'note': dict(note)
        }), 201
        
    except Exception as e:
        app.logger.error(f"Error creating sticky note: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/sticky-notes/<int:note_id>', methods=['PUT'])
@login_required
@role_required(['admin'])
def update_sticky_note(note_id):
    """Update an existing sticky note"""
    try:
        data = request.get_json()
        
        if not data:
            return jsonify({'status': 'error', 'error': 'No data provided'}), 400
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT id FROM sticky_notes WHERE id = ?', (note_id,))
        if not cursor.fetchone():
            conn.close()
            return jsonify({'status': 'error', 'error': 'Sticky note not found'}), 404
        
        update_fields = []
        update_values = []
        
        if 'note_text' in data:
            note_text = data['note_text'].strip()
            if not note_text:
                conn.close()
                return jsonify({'status': 'error', 'error': 'Note text cannot be empty'}), 400
            if len(note_text) > 200:
                conn.close()
                return jsonify({'status': 'error', 'error': 'Note text must be 200 characters or less'}), 400
            update_fields.append('note_text = ?')
            update_values.append(note_text)
        
        if 'position' in data:
            position = data['position']
            
            cursor.execute('SELECT position FROM sticky_notes WHERE id = ?', (note_id,))
            old_position = cursor.fetchone()['position']
            
            if old_position != position:
                if position is None:
                    cursor.execute('''
                        UPDATE sticky_notes 
                        SET position = position - 1 
                        WHERE position > ? AND position IS NOT NULL
                    ''', (old_position,))
                elif old_position is None:
                    cursor.execute('''
                        UPDATE sticky_notes 
                        SET position = position + 1 
                        WHERE position >= ? AND position IS NOT NULL
                    ''', (position,))
                else:
                    if position > old_position:
                        cursor.execute('''
                            UPDATE sticky_notes 
                            SET position = position - 1 
                            WHERE position > ? AND position <= ?
                        ''', (old_position, position))
                    else:
                        cursor.execute('''
                            UPDATE sticky_notes 
                            SET position = position + 1 
                            WHERE position >= ? AND position < ?
                        ''', (position, old_position))
            
            update_fields.append('position = ?')
            update_values.append(position if position is not None else None)
        
        if 'is_active' in data:
            update_fields.append('is_active = ?')
            update_values.append(1 if data['is_active'] else 0)
        
        if not update_fields:
            conn.close()
            return jsonify({'status': 'error', 'error': 'No fields to update'}), 400
        
        update_fields.append('updated_at = CURRENT_TIMESTAMP')
        update_values.append(note_id)
        
        cursor.execute(f"UPDATE sticky_notes SET {', '.join(update_fields)} WHERE id = ?", update_values)
        conn.commit()
        
        cursor.execute('SELECT id, note_text, position, is_active, created_at, updated_at FROM sticky_notes WHERE id = ?', (note_id,))
        note = cursor.fetchone()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'message': 'Sticky note updated successfully',
            'note': dict(note)
        })
        
    except Exception as e:
        app.logger.error(f"Error updating sticky note: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/sticky-notes/<int:note_id>', methods=['DELETE'])
@login_required
@role_required(['admin'])
def delete_sticky_note(note_id):
    """Delete a sticky note"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT position FROM sticky_notes WHERE id = ?', (note_id,))
        note = cursor.fetchone()
        
        if not note:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Sticky note not found'}), 404
        
        old_position = note['position']
        
        cursor.execute('DELETE FROM sticky_notes WHERE id = ?', (note_id,))
        
        if old_position is not None:
            cursor.execute('''
                UPDATE sticky_notes 
                SET position = position - 1 
                WHERE position > ? AND position IS NOT NULL
            ''', (old_position,))
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'message': 'Sticky note deleted successfully'
        })
        
    except Exception as e:
        app.logger.error(f"Error deleting sticky note: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


# ==================== ADMIN DATABASE QUERY ENDPOINTS ====================

@app.route('/api/admin/db-schema', methods=['GET', 'OPTIONS'])
def admin_db_schema():
    """Get database schema information for admin query tool"""
    if request.method == 'OPTIONS':
        response = jsonify({'status': 'ok'})
        response.headers.add('Access-Control-Allow-Origin', 'http://localhost:8000')
        response.headers.add('Access-Control-Allow-Headers', 'Content-Type,Authorization')
        response.headers.add('Access-Control-Allow-Methods', 'GET,POST,PUT,DELETE,OPTIONS')
        response.headers.add('Access-Control-Allow-Credentials', 'true')
        return response, 200
    
    try:
        if 'user_id' not in session or not session.get('logged_in'):
            return jsonify({
                'status': 'error',
                'message': 'Authentication required'
            }), 401
        
        if session.get('role') != 'admin':
            return jsonify({
                'status': 'error',
                'message': 'Admin access required'
            }), 403
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")
        tables = cursor.fetchall()
        
        schema = {'tables': {}}
        
        for table in tables:
            table_name = table['name']
            
            cursor.execute(f'PRAGMA table_info("{table_name}")')
            columns = cursor.fetchall()
            
            column_list = []
            for col in columns:
                column_list.append({
                    'column_name': col[1],
                    'data_type': col[2],
                    'is_primary': col[5] == 1,
                    'is_nullable': 'YES' if col[3] == 0 else 'NO'
                })
            
            schema['tables'][table_name] = column_list
        
        conn.close()
        
        response = jsonify({
            'status': 'success',
            'schema': schema
        })
        response.headers.add('Access-Control-Allow-Origin', 'http://localhost:8000')
        response.headers.add('Access-Control-Allow-Credentials', 'true')
        return response
        
    except Exception as e:
        app.logger.error(f"Error getting schema: {str(e)}")
        app.logger.error(traceback.format_exc())
        response = jsonify({
            'status': 'error', 
            'message': str(e)
        })
        response.headers.add('Access-Control-Allow-Origin', 'http://localhost:8000')
        response.headers.add('Access-Control-Allow-Credentials', 'true')
        return response, 500


@app.route('/api/admin/execute-query', methods=['POST', 'OPTIONS'])
def admin_execute_query():
    """Execute SQL query (admin only)"""
    if request.method == 'OPTIONS':
        response = jsonify({'status': 'ok'})
        response.headers.add('Access-Control-Allow-Origin', 'http://localhost:8000')
        response.headers.add('Access-Control-Allow-Headers', 'Content-Type,Authorization')
        response.headers.add('Access-Control-Allow-Methods', 'GET,POST,PUT,DELETE,OPTIONS')
        response.headers.add('Access-Control-Allow-Credentials', 'true')
        return response, 200
    
    try:
        if 'user_id' not in session or not session.get('logged_in'):
            response = jsonify({
                'status': 'error',
                'message': 'Authentication required'
            })
            response.headers.add('Access-Control-Allow-Origin', 'http://localhost:8000')
            response.headers.add('Access-Control-Allow-Credentials', 'true')
            return response, 401
        
        if session.get('role') != 'admin':
            response = jsonify({
                'status': 'error',
                'message': 'Admin access required'
            })
            response.headers.add('Access-Control-Allow-Origin', 'http://localhost:8000')
            response.headers.add('Access-Control-Allow-Credentials', 'true')
            return response, 403
        
        data = request.get_json()
        query = data.get('query', '').strip()
        
        if not query:
            response = jsonify({'status': 'error', 'message': 'Query is required'})
            response.headers.add('Access-Control-Allow-Origin', 'http://localhost:8000')
            response.headers.add('Access-Control-Allow-Credentials', 'true')
            return response, 400
        
        query_upper = query.upper()
        
        dangerous_keywords = ['DROP DATABASE', 'DROP TABLE', 'TRUNCATE', 'ALTER DATABASE']
        for keyword in dangerous_keywords:
            if keyword in query_upper:
                response = jsonify({
                    'status': 'error', 
                    'message': f'Operation not allowed: {keyword}'
                })
                response.headers.add('Access-Control-Allow-Origin', 'http://localhost:8000')
                response.headers.add('Access-Control-Allow-Credentials', 'true')
                return response, 403
        
        app.logger.info(f"Admin user {session.get('username')} executing query: {query[:200]}")
        
        conn = get_db()
        cursor = conn.cursor()
        
        start_time = datetime.now()
        
        query_type = 'UNKNOWN'
        if query_upper.startswith('SELECT'):
            query_type = 'SELECT'
        elif query_upper.startswith('INSERT'):
            query_type = 'INSERT'
        elif query_upper.startswith('UPDATE'):
            query_type = 'UPDATE'
        elif query_upper.startswith('DELETE'):
            query_type = 'DELETE'
        elif query_upper.startswith('PRAGMA'):
            query_type = 'PRAGMA'
        
        try:
            if query_type == 'SELECT':
                cursor.execute(query)
                results = cursor.fetchall()
                results_list = [dict(row) for row in results]
                
                execution_time = (datetime.now() - start_time).total_seconds() * 1000
                
                response_data = {
                    'status': 'success',
                    'query_type': 'SELECT',
                    'results': results_list,
                    'row_count': len(results_list),
                    'execution_time': round(execution_time, 2)
                }
                
                response = jsonify(response_data)
                response.headers.add('Access-Control-Allow-Origin', 'http://localhost:8000')
                response.headers.add('Access-Control-Allow-Credentials', 'true')
                return response
                
            elif query_type in ['INSERT', 'UPDATE', 'DELETE']:
                cursor.execute(query)
                conn.commit()
                affected_rows = cursor.rowcount
                
                execution_time = (datetime.now() - start_time).total_seconds() * 1000
                
                response_data = {
                    'status': 'success',
                    'query_type': query_type,
                    'affected_rows': affected_rows,
                    'execution_time': round(execution_time, 2),
                    'message': f'{query_type} executed successfully'
                }
                
                if query_type == 'INSERT' and cursor.lastrowid:
                    response_data['last_insert_id'] = cursor.lastrowid
                
                response = jsonify(response_data)
                response.headers.add('Access-Control-Allow-Origin', 'http://localhost:8000')
                response.headers.add('Access-Control-Allow-Credentials', 'true')
                return response
                
            elif query_type == 'PRAGMA':
                cursor.execute(query)
                results = cursor.fetchall()
                results_list = [dict(row) for row in results]
                
                response = jsonify({
                    'status': 'success',
                    'query_type': 'PRAGMA',
                    'results': results_list,
                    'row_count': len(results_list)
                })
                response.headers.add('Access-Control-Allow-Origin', 'http://localhost:8000')
                response.headers.add('Access-Control-Allow-Credentials', 'true')
                return response
                
            else:
                cursor.execute(query)
                conn.commit()
                
                response = jsonify({
                    'status': 'success',
                    'query_type': 'UNKNOWN',
                    'message': 'Query executed successfully',
                    'affected_rows': cursor.rowcount
                })
                response.headers.add('Access-Control-Allow-Origin', 'http://localhost:8000')
                response.headers.add('Access-Control-Allow-Credentials', 'true')
                return response
                
        except sqlite3.Error as e:
            conn.rollback()
            response = jsonify({
                'status': 'error',
                'message': f'SQL Error: {str(e)}'
            })
            response.headers.add('Access-Control-Allow-Origin', 'http://localhost:8000')
            response.headers.add('Access-Control-Allow-Credentials', 'true')
            return response, 400
            
        finally:
            conn.close()
        
    except Exception as e:
        app.logger.error(f"Error executing admin query: {str(e)}")
        app.logger.error(traceback.format_exc())
        response = jsonify({
            'status': 'error',
            'message': f'Server error: {str(e)}'
        })
        response.headers.add('Access-Control-Allow-Origin', 'http://localhost:8000')
        response.headers.add('Access-Control-Allow-Credentials', 'true')
        return response, 500

# ==================== STATS ENDPOINTS ====================

@app.route('/api/stats/top-artists', methods=['GET'])
def get_top_artists_stats():
    """Get top selling artists by number of copies sold"""
    conn = get_db()
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT artist, COUNT(*) as copies_sold
        FROM records
        WHERE status_id = 3 AND artist IS NOT NULL AND artist != ''
        GROUP BY artist
        ORDER BY copies_sold DESC
         
    ''')
    
    results = cursor.fetchall()
    conn.close()
    
    artists = [row['artist'] for row in results]
    sales = [row['copies_sold'] for row in results]
    
    return jsonify({
        'status': 'success',
        'artists': artists,
        'sales': sales
    })


@app.route('/api/stats/sales-over-time', methods=['GET'])
def get_sales_over_time_stats():
    """Get sales revenue and units sold grouped by month"""
    conn = get_db()
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT 
            strftime('%Y-%m', date_sold) as month,
            COUNT(*) as units_sold,
            SUM(store_price) as total_revenue
        FROM records
        WHERE status_id = 3 AND date_sold IS NOT NULL
            AND date_sold >= date('now', '-12 months')
        GROUP BY strftime('%Y-%m', date_sold)
        ORDER BY month ASC
    ''')
    
    results = cursor.fetchall()
    conn.close()
    
    dates = [row['month'] for row in results]
    revenue = [float(row['total_revenue'] or 0) for row in results]
    units = [row['units_sold'] for row in results]
    
    return jsonify({
        'status': 'success',
        'dates': dates,
        'revenue': revenue,
        'units': units
    })



@app.route('/api/stats/top-genres', methods=['GET'])
def get_top_genres_stats():
    """Get top selling genres based on discogs_genre_raw"""
    conn = get_db()
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT 
            CASE 
                WHEN discogs_genre_raw IS NOT NULL AND discogs_genre_raw != '' 
                THEN discogs_genre_raw
                ELSE 'Unknown'
            END as genre,
            COUNT(*) as units_sold
        FROM records
        WHERE status_id = 3
        GROUP BY 
            CASE 
                WHEN discogs_genre_raw IS NOT NULL AND discogs_genre_raw != '' 
                THEN discogs_genre_raw
                ELSE 'Unknown'
            END
        ORDER BY units_sold DESC
        LIMIT 10
    ''')
    
    results = cursor.fetchall()
    conn.close()
    
    genres = [row['genre'] for row in results]
    sales = [row['units_sold'] for row in results]
    
    return jsonify({
        'status': 'success',
        'genres': genres,
        'sales': sales
    })


@app.route('/api/stats/sales-over-time-daily', methods=['GET'])
def get_sales_over_time_daily_stats():
    """Get daily sales revenue for all time (no smoothing)"""
    conn = get_db()
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT 
            date_sold as date,
            SUM(store_price) as total_revenue
        FROM records
        WHERE status_id = 3 AND date_sold IS NOT NULL
        GROUP BY date_sold
        ORDER BY date_sold ASC
    ''')
    
    results = cursor.fetchall()
    conn.close()
    
    dates = [row['date'] for row in results]
    revenue = [float(row['total_revenue'] or 0) for row in results]
    
    return jsonify({
        'status': 'success',
        'dates': dates,
        'revenue': revenue
    })


@app.route('/api/locations', methods=['GET'])
def get_locations():
    """Get all locations with hierarchy info, composed display name,
    count of Active records currently assigned to each location, the
    most recent last_seen timestamp among those records, and the
    effective (inherited) pricing trio for each location.

    Pricing inheritance: each of the three pricing columns resolves
    independently by walking up the parent chain. The lowest level
    where the column is non-NULL wins.

    Response row fields:
        id, name, parent_id, parent_name, display_name
        record_count, latest_last_seen
        pricing_markup_percent, pricing_price_step, pricing_max_markdown   (raw on this row)
        effective_markup, effective_step, effective_max_markdown           (resolved)
    """
    try:
        conn = get_db()
        cursor = conn.cursor()

        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='locations'")
        if not cursor.fetchone():
            conn.close()
            return jsonify({'status': 'success', 'locations': [], 'count': 0})

        cursor.execute('''
            WITH RECURSIVE location_pricing(
                location_id, effective_markup, effective_step, effective_max_markdown, depth
            ) AS (
                SELECT id,
                       pricing_markup_percent,
                       pricing_price_step,
                       pricing_max_markdown,
                       0
                FROM locations
                WHERE parent_id IS NULL
                UNION ALL
                SELECT l.id,
                       COALESCE(l.pricing_markup_percent, lp.effective_markup),
                       COALESCE(l.pricing_price_step,     lp.effective_step),
                       COALESCE(l.pricing_max_markdown,   lp.effective_max_markdown),
                       lp.depth + 1
                FROM locations l
                JOIN location_pricing lp ON l.parent_id = lp.location_id
            )
            SELECT
                l.id,
                l.name,
                l.parent_id,
                p.name AS parent_name,
                l.pricing_markup_percent,
                l.pricing_price_step,
                l.pricing_max_markdown,
                lp.effective_markup,
                lp.effective_step,
                lp.effective_max_markdown,
                (
                    SELECT COUNT(*)
                    FROM records r
                    WHERE r.location_id = l.id
                      AND r.status_id = 2
                ) AS record_count,
                (
                    SELECT MAX(r.last_seen)
                    FROM records r
                    WHERE r.location_id = l.id
                      AND r.status_id = 2
                      AND r.last_seen IS NOT NULL
                ) AS latest_last_seen
            FROM locations l
            LEFT JOIN locations p ON l.parent_id = p.id
            LEFT JOIN location_pricing lp ON lp.location_id = l.id
            ORDER BY
                COALESCE(p.name, l.name),
                CASE WHEN l.parent_id IS NULL THEN 0 ELSE 1 END,
                l.name
        ''')
        rows = cursor.fetchall()
        conn.close()

        locations = []
        for row in rows:
            locations.append({
                'id': row['id'],
                'name': row['name'],
                'parent_id': row['parent_id'],
                'parent_name': row['parent_name'],
                'display_name': build_location_display(row['parent_name'], row['name']),
                'record_count': row['record_count'] or 0,
                'latest_last_seen': row['latest_last_seen'],
                'pricing_markup_percent': row['pricing_markup_percent'],
                'pricing_price_step': row['pricing_price_step'],
                'pricing_max_markdown': row['pricing_max_markdown'],
                'effective_markup': row['effective_markup'],
                'effective_step': row['effective_step'],
                'effective_max_markdown': row['effective_max_markdown'],
            })

        return jsonify({
            'status': 'success',
            'locations': locations,
            'count': len(locations),
        })

    except Exception as e:
        app.logger.error(f"Error getting locations: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/locations', methods=['POST'])
@login_required
@role_required(['admin'])
def create_location():
    """Create a new location.

    Request body:
        {
            "name": "LT",
            "parent_id": 162,                 # optional
            "genre_id": 5,                    # optional
            "format_id": 1,                   # optional
            "pricing_markup_percent": 60,     # optional, nullable
            "pricing_price_step": 2,          # optional, nullable
            "pricing_max_markdown": 50        # optional, nullable
        }

    Pricing fields are nullable. NULL means "inherit from parent".
    """
    try:
        data = request.get_json()
        if not data:
            return jsonify({'status': 'error', 'error': 'No data provided'}), 400

        name = (data.get('name') or '').strip()
        if not name:
            return jsonify({'status': 'error', 'error': 'name is required'}), 400

        parent_id = data.get('parent_id')
        genre_id = data.get('genre_id')
        format_id = data.get('format_id')

        pricing_markup_percent = data.get('pricing_markup_percent')
        pricing_price_step = data.get('pricing_price_step')
        pricing_max_markdown = data.get('pricing_max_markdown')

        conn = get_db()
        cursor = conn.cursor()

        if parent_id is not None:
            cursor.execute('SELECT id FROM locations WHERE id = ?', (parent_id,))
            if not cursor.fetchone():
                conn.close()
                return jsonify({'status': 'error', 'error': f'parent_id {parent_id} not found'}), 400

        if genre_id is not None:
            cursor.execute('SELECT id FROM genres WHERE id = ?', (genre_id,))
            if not cursor.fetchone():
                conn.close()
                return jsonify({'status': 'error', 'error': f'genre_id {genre_id} not found'}), 400

        if format_id is not None:
            cursor.execute('SELECT id FROM formats WHERE id = ?', (format_id,))
            if not cursor.fetchone():
                conn.close()
                return jsonify({'status': 'error', 'error': f'format_id {format_id} not found'}), 400

        try:
            cursor.execute('''
                INSERT INTO locations (
                    name, genre_id, format_id, parent_id,
                    pricing_markup_percent, pricing_price_step, pricing_max_markdown
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (
                name, genre_id, format_id, parent_id,
                pricing_markup_percent, pricing_price_step, pricing_max_markdown
            ))
            new_id = cursor.lastrowid
            conn.commit()
        except sqlite3.IntegrityError as ie:
            conn.close()
            return jsonify({'status': 'error', 'error': f'Duplicate or invalid: {str(ie)}'}), 400

        cursor.execute('''
            WITH RECURSIVE location_pricing(
                location_id, effective_markup, effective_step, effective_max_markdown, depth
            ) AS (
                SELECT id,
                       pricing_markup_percent,
                       pricing_price_step,
                       pricing_max_markdown,
                       0
                FROM locations
                WHERE parent_id IS NULL
                UNION ALL
                SELECT l.id,
                       COALESCE(l.pricing_markup_percent, lp.effective_markup),
                       COALESCE(l.pricing_price_step,     lp.effective_step),
                       COALESCE(l.pricing_max_markdown,   lp.effective_max_markdown),
                       lp.depth + 1
                FROM locations l
                JOIN location_pricing lp ON l.parent_id = lp.location_id
            )
            SELECT
                l.id, l.name, l.parent_id, p.name AS parent_name,
                l.pricing_markup_percent, l.pricing_price_step, l.pricing_max_markdown,
                lp.effective_markup, lp.effective_step, lp.effective_max_markdown
            FROM locations l
            LEFT JOIN locations p ON l.parent_id = p.id
            LEFT JOIN location_pricing lp ON lp.location_id = l.id
            WHERE l.id = ?
        ''', (new_id,))
        row = cursor.fetchone()
        conn.close()

        return jsonify({
            'status': 'success',
            'location': {
                'id': row['id'],
                'name': row['name'],
                'parent_id': row['parent_id'],
                'parent_name': row['parent_name'],
                'display_name': build_location_display(row['parent_name'], row['name']),
                'pricing_markup_percent': row['pricing_markup_percent'],
                'pricing_price_step': row['pricing_price_step'],
                'pricing_max_markdown': row['pricing_max_markdown'],
                'effective_markup': row['effective_markup'],
                'effective_step': row['effective_step'],
                'effective_max_markdown': row['effective_max_markdown'],
            }
        }), 201

    except Exception as e:
        app.logger.error(f"Error creating location: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/locations/<int:location_id>/pricing', methods=['PUT'])
@login_required
@role_required(['admin'])
def update_location_pricing(location_id):
    """Set or clear the pricing trio on a single location.

    Request body — any subset of:
        {
            "pricing_markup_percent": 60,   # number, or null to clear
            "pricing_price_step": 2,
            "pricing_max_markdown": 50
        }

    Omitted fields are left unchanged.
    Explicit null clears that field (reverts to inheritance).

    Returns the updated row including the resolved effective values.
    """
    try:
        data = request.get_json()
        if data is None:
            return jsonify({'status': 'error', 'error': 'No data provided'}), 400

        conn = get_db()
        cursor = conn.cursor()

        cursor.execute('SELECT id FROM locations WHERE id = ?', (location_id,))
        if not cursor.fetchone():
            conn.close()
            return jsonify({'status': 'error', 'error': f'Location #{location_id} not found'}), 404

        updates = []
        params = []

        if 'pricing_markup_percent' in data:
            val = data['pricing_markup_percent']
            if val is not None:
                try:
                    val = float(val)
                except (TypeError, ValueError):
                    conn.close()
                    return jsonify({'status': 'error', 'error': 'pricing_markup_percent must be a number or null'}), 400
            updates.append('pricing_markup_percent = ?')
            params.append(val)

        if 'pricing_price_step' in data:
            val = data['pricing_price_step']
            if val is not None:
                try:
                    val = float(val)
                except (TypeError, ValueError):
                    conn.close()
                    return jsonify({'status': 'error', 'error': 'pricing_price_step must be a number or null'}), 400
                if val < 0:
                    conn.close()
                    return jsonify({'status': 'error', 'error': 'pricing_price_step must be >= 0'}), 400
            updates.append('pricing_price_step = ?')
            params.append(val)

        if 'pricing_max_markdown' in data:
            val = data['pricing_max_markdown']
            if val is not None:
                try:
                    val = abs(float(val))
                except (TypeError, ValueError):
                    conn.close()
                    return jsonify({'status': 'error', 'error': 'pricing_max_markdown must be a number or null'}), 400
                if val > 100:
                    conn.close()
                    return jsonify({'status': 'error', 'error': 'pricing_max_markdown must be <= 100'}), 400
            updates.append('pricing_max_markdown = ?')
            params.append(val)

        if not updates:
            conn.close()
            return jsonify({'status': 'error', 'error': 'No pricing fields provided'}), 400

        params.append(location_id)
        cursor.execute(
            f"UPDATE locations SET {', '.join(updates)} WHERE id = ?",
            params
        )
        conn.commit()

        cursor.execute('''
            WITH RECURSIVE location_pricing(
                location_id, effective_markup, effective_step, effective_max_markdown, depth
            ) AS (
                SELECT id,
                       pricing_markup_percent,
                       pricing_price_step,
                       pricing_max_markdown,
                       0
                FROM locations
                WHERE parent_id IS NULL
                UNION ALL
                SELECT l.id,
                       COALESCE(l.pricing_markup_percent, lp.effective_markup),
                       COALESCE(l.pricing_price_step,     lp.effective_step),
                       COALESCE(l.pricing_max_markdown,   lp.effective_max_markdown),
                       lp.depth + 1
                FROM locations l
                JOIN location_pricing lp ON l.parent_id = lp.location_id
            )
            SELECT
                l.id, l.name, l.parent_id, p.name AS parent_name,
                l.pricing_markup_percent, l.pricing_price_step, l.pricing_max_markdown,
                lp.effective_markup, lp.effective_step, lp.effective_max_markdown
            FROM locations l
            LEFT JOIN locations p ON l.parent_id = p.id
            LEFT JOIN location_pricing lp ON lp.location_id = l.id
            WHERE l.id = ?
        ''', (location_id,))
        row = cursor.fetchone()
        conn.close()

        return jsonify({
            'status': 'success',
            'location': {
                'id': row['id'],
                'name': row['name'],
                'parent_id': row['parent_id'],
                'parent_name': row['parent_name'],
                'display_name': build_location_display(row['parent_name'], row['name']),
                'pricing_markup_percent': row['pricing_markup_percent'],
                'pricing_price_step': row['pricing_price_step'],
                'pricing_max_markdown': row['pricing_max_markdown'],
                'effective_markup': row['effective_markup'],
                'effective_step': row['effective_step'],
                'effective_max_markdown': row['effective_max_markdown'],
            }
        })

    except Exception as e:
        app.logger.error(f"Error updating location pricing: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/locations/<int:location_id>/clear-records', methods=['POST'])
@login_required
@role_required(['admin'])
def clear_location_records(location_id):
    """Set records.location_id = NULL for every record at this location
    and every descendant location. Records themselves are not modified
    beyond the location fields.

    Also clears location_index, since it is only meaningful when a
    record is assigned to a leaf location.
    """
    try:
        conn = get_db()
        cursor = conn.cursor()

        # Verify the location exists
        cursor.execute('SELECT id FROM locations WHERE id = ?', (location_id,))
        if not cursor.fetchone():
            conn.close()
            return jsonify({'status': 'error', 'error': f'Location #{location_id} not found'}), 404

        # Collect this location's id plus all descendants.
        # Two-level tree today, but a recursive walk is future-proof.
        cursor.execute('''
            WITH RECURSIVE subtree(id) AS (
                SELECT id FROM locations WHERE id = ?
                UNION ALL
                SELECT l.id FROM locations l
                JOIN subtree s ON l.parent_id = s.id
            )
            SELECT id FROM subtree
        ''', (location_id,))
        ids = [row['id'] for row in cursor.fetchall()]

        if not ids:
            conn.close()
            return jsonify({'status': 'error', 'error': 'No locations in subtree'}), 400

        placeholders = ','.join('?' for _ in ids)
        cursor.execute(f'''
            UPDATE records
            SET location_id = NULL,
                location_index = NULL
            WHERE location_id IN ({placeholders})
        ''', ids)

        cleared = cursor.rowcount
        conn.commit()
        conn.close()

        app.logger.info(f"Cleared {cleared} records from location subtree of #{location_id}")

        return jsonify({
            'status': 'success',
            'cleared': cleared,
            'location_id': location_id,
            'subtree_size': len(ids)
        })

    except Exception as e:
        app.logger.error(f"Error clearing location records: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/locations/<int:location_id>', methods=['DELETE'])
@login_required
@role_required(['admin'])
def delete_location(location_id):
    """Delete a location. Refuses if the location has any records
    pointing at it, or if it has any child locations.
    """
    try:
        conn = get_db()
        cursor = conn.cursor()

        # Verify the location exists
        cursor.execute('SELECT id, name FROM locations WHERE id = ?', (location_id,))
        loc = cursor.fetchone()
        if not loc:
            conn.close()
            return jsonify({'status': 'error', 'error': f'Location #{location_id} not found'}), 404

        # Refuse if any records point at this location
        cursor.execute('SELECT COUNT(*) AS n FROM records WHERE location_id = ?', (location_id,))
        record_count = cursor.fetchone()['n']
        if record_count > 0:
            conn.close()
            return jsonify({
                'status': 'error',
                'error': f'Cannot delete: {record_count} record(s) still assigned to this location. '
                         f'Clear them first.'
            }), 400

        # Refuse if the location has children
        cursor.execute('SELECT COUNT(*) AS n FROM locations WHERE parent_id = ?', (location_id,))
        child_count = cursor.fetchone()['n']
        if child_count > 0:
            conn.close()
            return jsonify({
                'status': 'error',
                'error': f'Cannot delete: {child_count} child location(s) still under this location. '
                         f'Delete the children first.'
            }), 400

        # Safe to delete
        cursor.execute('DELETE FROM locations WHERE id = ?', (location_id,))
        conn.commit()
        conn.close()

        app.logger.info(f"Deleted location #{location_id} ({loc['name']})")

        return jsonify({
            'status': 'success',
            'deleted_id': location_id,
            'deleted_name': loc['name']
        })

    except Exception as e:
        app.logger.error(f"Error deleting location: {str(e)}")
        app.logger.traceback = None
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500

# ==================== MARKUP RULES ENDPOINTS ====================

@app.route('/api/stats/created-at-distribution', methods=['GET'])
def get_created_at_distribution_stats():
    """Get distribution of records by created_at month"""
    conn = get_db()
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT 
            strftime('%Y-%m', created_at) as month,
            COUNT(*) as count
        FROM records
        WHERE created_at IS NOT NULL
        GROUP BY strftime('%Y-%m', created_at)
        ORDER BY month ASC
    ''')
    
    results = cursor.fetchall()
    conn.close()
    
    months = [row['month'] for row in results]
    counts = [row['count'] for row in results]
    
    return jsonify({
        'status': 'success',
        'months': months,
        'counts': counts
    })

@app.route('/api/discogs/bulk-mark-paid-orders-sold', methods=['POST'])
@login_required
@role_required(['admin'])
def bulk_mark_paid_orders_sold():
    """
    Find all Discogs orders with status 'Payment Received' or 'Shipped',
    extract PIGSTYLE IDs from items, and mark those records as sold (status_id = 4).
    Does not touch any price columns.
    """
    try:
        TOKEN = os.environ.get('DISCOGS_USER_TOKEN')
        if not TOKEN:
            return jsonify({'status': 'error', 'error': 'Discogs token not configured'}), 500

        handler = DiscogsHandler(TOKEN)

        all_orders = []
        for status in ('Payment Received', 'Shipped'):
            all_orders.extend(handler.get_all_orders(status=status) or [])

        if not all_orders:
            return jsonify({'status': 'success', 'message': 'No matching orders found',
                            'marked': 0, 'skipped': 0, 'not_found': 0, 'details': []})

        conn = get_db()
        cursor = conn.cursor()

        marked = 0
        skipped = 0
        not_found = 0
        no_pigstyle = 0
        details = []

        today = datetime.now().strftime('%Y-%m-%d')

        for order in all_orders:
            order_id = order.get('order_id')
            items = order.get('items', [])
            for item in items:
                comments = (item.get('condition_comments') or '') + ' ' + (item.get('private_comments') or '')
                match = re.search(r'\[PIGSTYLE ID:\s*(\d+)\]', comments, re.IGNORECASE)
                if not match:
                    no_pigstyle += 1
                    continue

                pid = int(match.group(1))

                cursor.execute('SELECT id, status_id, artist, title FROM records WHERE id = ?', (pid,))
                rec = cursor.fetchone()
                if not rec:
                    not_found += 1
                    details.append({'pigstyle_id': pid, 'order_id': order_id, 'result': 'not_found'})
                    continue

                if rec['status_id'] in (3, 4):
                    skipped += 1
                    details.append({'pigstyle_id': pid, 'order_id': order_id,
                                    'result': 'already_sold', 'status_id': rec['status_id']})
                    continue

                cursor.execute('''
                    UPDATE records
                    SET status_id = 4,
                        date_sold = ?
                    WHERE id = ?
                ''', (today, pid))
                marked += 1
                details.append({
                    'pigstyle_id': pid,
                    'order_id': order_id,
                    'result': 'marked_sold',
                    'artist': rec['artist'],
                    'title': rec['title']
                })

        conn.commit()
        conn.close()

        return jsonify({
            'status': 'success',
            'message': f'Marked {marked} records as sold on Discogs',
            'marked': marked,
            'skipped': skipped,
            'not_found': not_found,
            'no_pigstyle': no_pigstyle,
            'orders_scanned': len(all_orders),
            'details': details
        })

    except Exception as e:
        app.logger.error(f"Bulk mark sold error: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/price-estimate-v3', methods=['POST'])
def price_estimate_v3():
    """Price estimate - uses Discogs price suggestions directly"""
    import requests
    import re
    
    app.logger.info("=" * 60)
    app.logger.info("🔍 PRICE ESTIMATE V3 CALLED")
    
    data = request.json
    catalog_number = data.get('catalog_number', '').strip()
    media_condition = data.get('media_condition', '').strip()
    sleeve_condition = data.get('sleeve_condition', '').strip()
    
    if not catalog_number:
        return jsonify({'status': 'error', 'error': 'catalog_number is required'}), 400
    if not media_condition:
        return jsonify({'status': 'error', 'error': 'media_condition is required'}), 400
    if not sleeve_condition:
        return jsonify({'status': 'error', 'error': 'sleeve_condition is required'}), 400
    
    discogs_token = os.environ.get('DISCOGS_USER_TOKEN')
    if not discogs_token:
        return jsonify({'status': 'error', 'error': 'DISCOGS_USER_TOKEN not configured'}), 500
    
    headers = {
        'User-Agent': 'PigStyleMusic/1.0',
        'Authorization': f'Discogs token={discogs_token}'
    }
    
    app.logger.info(f"🔍 Searching for catalog: {catalog_number}")
    search_url = "https://api.discogs.com/database/search"
    params = {'q': catalog_number, 'type': 'release', 'per_page': 10}
    
    search_response = requests.get(search_url, headers=headers, params=params, timeout=10)
    
    if search_response.status_code != 200:
        return jsonify({'status': 'error', 'error': f'Discogs search failed: {search_response.status_code}'}), 500
    
    search_data = search_response.json()
    results = search_data.get('results', [])
    
    if not results:
        return jsonify({'status': 'error', 'error': f'No release found for catalog: {catalog_number}'}), 404
    
    release = None
    catalog_normalized = catalog_number.lower().replace(' ', '').replace('-', '')
    
    for result in results:
        catno = result.get('catno', '').lower().replace(' ', '').replace('-', '')
        if catalog_normalized in catno:
            release = result
            break
    
    if not release:
        return jsonify({
            'status': 'error',
            'error': f'No exact match for: {catalog_number}',
            'suggestions': [r.get('catno', '') for r in results[:5]]
        }), 404
    
    release_id = release['id']
    app.logger.info(f"✅ Found release ID: {release_id}")
    
    app.logger.info(f"💰 Getting price suggestions for release: {release_id}")
    price_url = f"https://api.discogs.com/marketplace/price_suggestions/{release_id}"
    
    price_response = requests.get(price_url, headers=headers, timeout=10)
    
    if price_response.status_code != 200:
        return jsonify({
            'status': 'error',
            'error': f'Failed to get price suggestions: {price_response.status_code}'
        }), 500
    
    price_data = price_response.json()
    
    if not price_data:
        return jsonify({
            'status': 'error',
            'error': f'No price data available for release {release_id}'
        }), 404
    
    condition_map = {
        'mint': 'Mint (M)',
        'near mint': 'Near Mint (NM or M-)',
        'very good plus': 'Very Good Plus (VG+)',
        'very good': 'Very Good (VG)',
        'good plus': 'Good Plus (G+)',
        'good': 'Good (G)',
        'fair': 'Fair (F)',
        'poor': 'Poor (P)'
    }
    
    media_clean = media_condition.lower().strip()
    media_clean = re.sub(r'\s*\([^)]*\)', '', media_clean).strip()
    
    condition_key = None
    for key in condition_map:
        if key in media_clean:
            condition_key = condition_map[key]
            break
    
    if not condition_key:
        return jsonify({
            'status': 'error',
            'error': f'Unknown condition: {media_condition}',
            'valid_conditions': list(condition_map.values())
        }), 400
    
    if condition_key not in price_data:
        return jsonify({
            'status': 'error',
            'error': f'No price data for condition: {condition_key}',
            'available_conditions': list(price_data.keys())
        }), 404
    
    condition_price = price_data[condition_key]
    estimated_price = condition_price.get('value')
    
    if estimated_price is None or estimated_price == 0:
        return jsonify({
            'status': 'error',
            'error': f'Price is $0 for condition: {condition_key}'
        }), 404
    
    app.logger.info(f"💰 Price for {condition_key}: ${estimated_price}")
    
    stats_url = f"https://api.discogs.com/releases/{release_id}/stats"
    stats_response = requests.get(stats_url, headers=headers, timeout=10)
    stats = stats_response.json() if stats_response.status_code == 200 else {}
    
    wants = stats.get('community', {}).get('want', 0)
    haves = stats.get('community', {}).get('have', 0)
    
    confidence = 50
    if wants > 0:
        confidence += 10
    if haves > 0:
        confidence += 10
    if wants > 100:
        confidence += 10
    if haves > 100:
        confidence += 10
    
    all_prices = [data.get('value', 0) for data in price_data.values() if data.get('value')]
    min_price = min(all_prices) if all_prices else estimated_price
    max_price = max(all_prices) if all_prices else estimated_price
    
    result = {
        'status': 'success',
        'catalog_number': catalog_number,
        'release_id': release_id,
        'condition': condition_key,
        'estimated_price': round(estimated_price, 2),
        'price_range_low': round(min_price, 2),
        'price_range_high': round(max_price, 2),
        'confidence_score': min(confidence, 100),
        'condition_multiplier': 1.0,
        'demand_adjustment': 1.0,
        'base_median_price': round(estimated_price, 2),
        'want_have_ratio': round(wants / haves, 2) if haves > 0 else 0,
        'num_sales': 0
    }
    
    app.logger.info(f"✅ Returning price: ${result['estimated_price']}")
    return jsonify(result)

# ==================== SUBSCRIPTION ENDPOINTS ====================

 

def send_alert_notification(email, artist, title, action='new'):
    """Send admin notification for new alert subscription."""
    try:
        admin_conn = get_db()
        admin_cursor = admin_conn.cursor()
        admin_cursor.execute('SELECT email FROM users WHERE role = "admin" AND email IS NOT NULL')
        admins = admin_cursor.fetchall()
        admin_conn.close()
        
        for admin in admins:
            subject = f"🔔 New Record Alert: {artist}"
            body = f"""
New record alert subscription!

Email: {email}
Artist: {artist}
Title: {title or 'Any'}
Action: {action}

View in Admin Panel:
https://www.pigstylemusic.com/admin#email-subscriptions
            """
            send_email(admin['email'], subject, body, from_name="PigStyle Music Alerts")
    except Exception as e:
        app.logger.error(f"Error sending alert notification email: {str(e)}")


@app.route('/api/subscriptions/<int:subscription_id>', methods=['PUT'])
@login_required
@role_required(['admin'])
def update_subscription(subscription_id):
    """Update a subscription - also supports marking as read via notified field"""
    try:
        data = request.get_json()
        
        if not data:
            return jsonify({'status': 'error', 'error': 'No data provided'}), 400
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT id, email FROM email_subscriptions WHERE id = ?', (subscription_id,))
        existing = cursor.fetchone()
        if not existing:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Subscription not found'}), 404
        
        updates = []
        params = []
        
        if 'email' in data:
            email = data['email'].strip().lower()
            if not email or '@' not in email or '.' not in email:
                conn.close()
                return jsonify({'status': 'error', 'error': 'Valid email address required'}), 400
            updates.append('email = ?')
            params.append(email)
        
        if 'artist' in data:
            updates.append('artist = ?')
            params.append(data['artist'].strip() or None)
        
        if 'title' in data:
            updates.append('title = ?')
            params.append(data['title'].strip() or None)
        
        if 'catalog_number' in data:
            updates.append('catalog_number = ?')
            params.append(data['catalog_number'].strip() or None)
        
        if 'is_active' in data:
            updates.append('is_active = ?')
            params.append(1 if data['is_active'] else 0)
        
        if 'mark_read' in data:
            updates.append('notified = ?')
            params.append(1 if data['mark_read'] else 0)
        
        if 'mark_unread' in data:
            updates.append('notified = ?')
            params.append(0 if data['mark_unread'] else 1)
        
        if not updates:
            conn.close()
            return jsonify({'status': 'error', 'error': 'No fields to update'}), 400
        
        updates.append('updated_at = CURRENT_TIMESTAMP')
        params.append(subscription_id)
        
        cursor.execute(f'''
            UPDATE email_subscriptions 
            SET {', '.join(updates)}
            WHERE id = ?
        ''', params)
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'message': 'Subscription updated successfully'
        })
        
    except Exception as e:
        app.logger.error(f"Error updating subscription: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/subscriptions/<int:subscription_id>', methods=['DELETE'])
@login_required
@role_required(['admin'])
def delete_subscription(subscription_id):
    """Permanently delete a subscription"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT id, email FROM email_subscriptions WHERE id = ?', (subscription_id,))
        sub = cursor.fetchone()
        
        if not sub:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Subscription not found'}), 404
        
        cursor.execute('DELETE FROM email_subscriptions WHERE id = ?', (subscription_id,))
        
        conn.commit()
        conn.close()
        
        app.logger.info(f"Subscription deleted: {sub['email']} (ID: {subscription_id})")
        
        return jsonify({
            'status': 'success',
            'message': 'Subscription deleted successfully'
        })
        
    except Exception as e:
        app.logger.error(f"Error deleting subscription: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/subscriptions/deactivate-all', methods=['POST'])
@login_required
@role_required(['admin'])
def deactivate_all_subscriptions():
    """Deactivate all active subscriptions"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            UPDATE email_subscriptions 
            SET is_active = 0, updated_at = CURRENT_TIMESTAMP
            WHERE is_active = 1
        ''')
        
        affected = cursor.rowcount
        conn.commit()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'message': f'Deactivated {affected} subscriptions',
            'count': affected
        })
        
    except Exception as e:
        app.logger.error(f"Error deactivating all subscriptions: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/subscriptions/notifications/count', methods=['GET'])
@login_required
@role_required(['admin'])
def get_unread_notification_count():
    """Get count of unread subscription notifications"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT COUNT(*) as count 
            FROM email_subscriptions 
            WHERE notified = 0 AND is_active = 1
        ''')
        
        result = cursor.fetchone()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'count': result['count'] if result else 0
        })
        
    except Exception as e:
        app.logger.error(f"Error getting notification count: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/subscriptions/notifications', methods=['GET'])
@login_required
@role_required(['admin'])
def get_notifications():
    """Get all unread subscriptions (notified = 0)"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT 
                id,
                email,
                artist,
                title,
                catalog_number,
                created_at,
                notified
            FROM email_subscriptions
            WHERE notified = 0 AND is_active = 1
            ORDER BY created_at DESC
            LIMIT 100
        ''')
        
        rows = cursor.fetchall()
        conn.close()
        
        notifications = []
        for row in rows:
            notifications.append({
                'id': row['id'],
                'subscription_id': row['id'],
                'email': row['email'],
                'artist': row['artist'],
                'title': row['title'],
                'catalog_number': row['catalog_number'],
                'created_at': row['created_at'],
                'is_read': row['notified'] == 1
            })
        
        return jsonify({
            'status': 'success',
            'notifications': notifications,
            'count': len(notifications)
        })
        
    except Exception as e:
        app.logger.error(f"Error getting notifications: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/subscriptions', methods=['GET'])
@login_required
@role_required(['admin'])
def get_subscriptions():
    """Get all subscriptions with filtering and pagination"""
    try:
        search = request.args.get('search', '').strip()
        status = request.args.get('status', 'all')
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 50, type=int)
        
        notified_filter = request.args.get('notified')
        
        offset = (page - 1) * per_page
        
        conn = get_db()
        cursor = conn.cursor()
        
        query = '''
            SELECT id, email, artist, title, catalog_number, created_at, is_active, notified
            FROM email_subscriptions
            WHERE 1=1
        '''
        params = []
        
        if search:
            query += ''' AND (
                email LIKE ? OR 
                COALESCE(artist, '') LIKE ? OR 
                COALESCE(title, '') LIKE ? OR 
                COALESCE(catalog_number, '') LIKE ?
            )'''
            search_term = f'%{search}%'
            params.extend([search_term, search_term, search_term, search_term])
        
        if status == 'active':
            query += ' AND is_active = 1'
        elif status == 'inactive':
            query += ' AND is_active = 0'
        
        if notified_filter is not None:
            query += ' AND notified = ?'
            params.append(int(notified_filter))
        
        count_query = query.replace(
            'SELECT id, email, artist, title, catalog_number, created_at, is_active, notified',
            'SELECT COUNT(*) as total'
        )
        cursor.execute(count_query, params)
        total = cursor.fetchone()['total']
        
        query += ' ORDER BY created_at DESC LIMIT ? OFFSET ?'
        params.extend([per_page, offset])
        
        cursor.execute(query, params)
        rows = cursor.fetchall()
        conn.close()
        
        subscriptions = []
        for row in rows:
            sub = {
                'id': row['id'],
                'email': row['email'],
                'artist': row['artist'],
                'title': row['title'],
                'catalog_number': row['catalog_number'],
                'created_at': row['created_at'],
                'is_active': bool(row['is_active']),
                'notified': bool(row['notified']),
                'is_new': row['notified'] == 0
            }
            subscriptions.append(sub)
        
        return jsonify({
            'status': 'success',
            'subscriptions': subscriptions,
            'total': total,
            'page': page,
            'per_page': per_page
        })
        
    except Exception as e:
        app.logger.error(f"Error getting subscriptions: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/subscriptions/<int:subscription_id>', methods=['DELETE'])
def unsubscribe(subscription_id):
    """Unsubscribe (deactivate a subscription)"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT id, email FROM email_subscriptions WHERE id = ?', (subscription_id,))
        sub = cursor.fetchone()
        
        if not sub:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Subscription not found'}), 404
        
        cursor.execute('UPDATE email_subscriptions SET is_active = 0 WHERE id = ?', (subscription_id,))
        conn.commit()
        conn.close()
        
        app.logger.info(f"Unsubscribed: {sub['email']} (ID: {subscription_id})")
        
        return jsonify({'status': 'success', 'message': 'Unsubscribed successfully'})
        
    except Exception as e:
        app.logger.error(f"Error unsubscribing: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


# ============================================================
# ============================================================
# ACCOUNTING ENDPOINTS
# ============================================================
# ============================================================

# ==================== ACCOUNTING: ACCOUNTS ====================

@app.route('/api/accounting/accounts', methods=['GET'])
@login_required
@role_required(['admin'])
def accounting_get_accounts():
    """Get chart of accounts for dropdowns"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('SELECT id, code, name, type FROM accounts ORDER BY code')
        accounts = cursor.fetchall()
        conn.close()
        return jsonify({
            'status': 'success',
            'accounts': [dict(row) for row in accounts]
        })
    except Exception as e:
        app.logger.error(f"Error fetching accounts: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/accounting/journal', methods=['GET'])
@login_required
@role_required(['admin'])
def accounting_get_journal():
    try:
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 20, type=int)
        account_id = request.args.get('account_id', type=int)
        search = request.args.get('search', '').strip()
        unbalanced_only = request.args.get('unbalanced_only', 'false').lower() == 'true'
        offset = (page - 1) * per_page

        conn = get_db()
        cursor = conn.cursor()

        entry_query = '''
            SELECT id, transaction_date, description, source_type, source_id
            FROM journal_entries
            WHERE 1=1
        '''
        params = []

        if search:
            entry_query += ' AND (description LIKE ? OR source_id LIKE ?)'
            search_term = f'%{search}%'
            params.append(search_term)
            params.append(search_term)

        if account_id:
            entry_query += ''' AND EXISTS (
                SELECT 1 FROM journal_lines jl 
                WHERE jl.journal_entry_id = journal_entries.id 
                AND jl.account_id = ?
            )'''
            params.append(account_id)

        if unbalanced_only:
            entry_query += ''' AND journal_entries.id IN (
                SELECT je2.id
                FROM journal_entries je2
                JOIN journal_lines jl2 ON jl2.journal_entry_id = je2.id
                GROUP BY je2.id
                HAVING COALESCE(SUM(jl2.debit_amount), 0) != COALESCE(SUM(jl2.credit_amount), 0)
            )'''

        count_query = entry_query.replace(
            'SELECT id, transaction_date, description, source_type, source_id',
            'SELECT COUNT(*) as total'
        )
        cursor.execute(count_query, params)
        total = cursor.fetchone()['total']

        entry_query += ' ORDER BY transaction_date DESC, id DESC LIMIT ? OFFSET ?'
        params.extend([per_page, offset])
        cursor.execute(entry_query, params)
        entries_rows = cursor.fetchall()

        entries = []
        for entry in entries_rows:
            lines_query = '''
                SELECT jl.id, jl.account_id, jl.debit_amount, jl.credit_amount,
                       a.code, a.name, a.type
                FROM journal_lines jl
                LEFT JOIN accounts a ON a.id = jl.account_id
                WHERE jl.journal_entry_id = ?
            '''
            cursor.execute(lines_query, (entry['id'],))
            lines = cursor.fetchall()

            debit_total = 0
            credit_total = 0
            debit_account = ''
            credit_account = ''

            for line in lines:
                if line['debit_amount'] and line['debit_amount'] > 0:
                    debit_total += line['debit_amount'] / 100.0
                    if line['code']:
                        debit_account = f"{line['code']} - {line['name']}"
                if line['credit_amount'] and line['credit_amount'] > 0:
                    credit_total += line['credit_amount'] / 100.0
                    if line['code']:
                        credit_account = f"{line['code']} - {line['name']}"

            difference = debit_total - credit_total
            
            entries.append({
                'id': entry['id'],
                'transaction_date': entry['transaction_date'],
                'description': entry['description'] or '',
                'source_type': entry['source_type'] or '',
                'source_id': entry['source_id'] or '',
                'debit_account': debit_account,
                'debit_amount': debit_total,
                'credit_account': credit_account,
                'credit_amount': credit_total,
                'difference': round(difference, 2)
            })

        conn.close()
        return jsonify({
            'status': 'success',
            'entries': entries,
            'total': total,
            'page': page,
            'per_page': per_page
        })
    except Exception as e:
        app.logger.error(f"Journal error: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

# ==================== ACCOUNTING: MANUAL ENTRY ====================

@app.route('/api/accounting/manual', methods=['POST'])
@login_required
@role_required(['admin'])
def accounting_post_manual():
    """Post a manual journal entry"""
    try:
        data = request.json
        if not data:
            return jsonify({'status': 'error', 'error': 'No data provided'}), 400
        
        date_str = data.get('date')
        description = data.get('description', '').strip()
        lines = data.get('lines', [])
        
        if not date_str or not lines:
            return jsonify({'status': 'error', 'error': 'Date and lines are required'}), 400
        
        total_debit = 0
        total_credit = 0
        for line in lines:
            debit = float(line.get('debit', 0))
            credit = float(line.get('credit', 0))
            if debit > 0 and credit > 0:
                return jsonify({'status': 'error', 'error': 'A line cannot have both debit and credit'}), 400
            if debit == 0 and credit == 0:
                return jsonify({'status': 'error', 'error': 'Line must have either debit or credit'}), 400
            total_debit += debit
            total_credit += credit
        
        if abs(total_debit - total_credit) > 0.001:
            return jsonify({'status': 'error', 'error': 'Debits and credits must balance'}), 400
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            INSERT INTO journal_entries (transaction_date, description, source_type, source_id)
            VALUES (?, ?, ?, ?)
        ''', (date_str, description, 'manual', 'admin'))
        entry_id = cursor.lastrowid
        
        for line in lines:
            debit_cents = int(round(float(line.get('debit', 0)) * 100))
            credit_cents = int(round(float(line.get('credit', 0)) * 100))
            account_id = int(line.get('account_id'))
            cursor.execute('''
                INSERT INTO journal_lines (journal_entry_id, account_id, debit_amount, credit_amount)
                VALUES (?, ?, ?, ?)
            ''', (entry_id, account_id, debit_cents, credit_cents))
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'message': 'Manual journal entry posted',
            'entry_id': entry_id
        })
    except Exception as e:
        app.logger.error(f"Manual entry error: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500



def process_order_for_accounting(order, conn, cursor):
    """
    Journal a completed sale into journal_entries_simple.

    Each journal line is one row:
        post_from = account money leaves
        post_to   = account money enters
        amount    = positive cents moved

    COGS is intentionally omitted here. Records in this schema do not carry
    a per-record cost column; batch-based COGS allocation is a separate
    concern. This function journals revenue (and optionally tax / fees /
    shipping if those columns are present on the order).
    """
    order = dict(order)
    order_id = order['id']
    app.logger.info(f"  → Journaling order {order_id}")

    cursor.execute('''
        SELECT oi.id, oi.record_id, oi.price_at_time
        FROM order_items oi
        WHERE oi.order_id = ?
    ''', (order_id,))
    items = cursor.fetchall()
    app.logger.info(f"    Found {len(items)} order items")

    try:
        cursor.execute('SELECT id, source, gross_amount FROM payments WHERE order_id = ?', (order_id,))
        payments = cursor.fetchall()
    except sqlite3.OperationalError:
        payments = []

    try:
        cursor.execute('SELECT id, fee_type, amount, source FROM fees WHERE order_id = ?', (order_id,))
        fees = cursor.fetchall()
    except sqlite3.OperationalError:
        fees = []

    try:
        cursor.execute('SELECT shipping_charged, postage_cost FROM shipments WHERE order_id = ?', (order_id,))
        shipping = cursor.fetchone()
        shipping = dict(shipping) if shipping else None
    except sqlite3.OperationalError:
        shipping = None

    payment_source = payments[0]['source'] if payments else 'cash'
    app.logger.info(f"    Payment source: {payment_source}")

    account_map = {
        'cash': '1015', 'paypal': '1020', 'square': '1030',
        'discogs': '1020', 'giftcard': '1015'
    }
    debit_account_code = account_map.get(payment_source, '1015')

    revenue_map = {
        'cash': '4001', 'paypal': '4003', 'square': '4000', 'discogs': '4003'
    }
    revenue_account_code = revenue_map.get(payment_source, '4000')

    cursor.execute('SELECT id, code FROM accounts')
    accounts = {row['code']: row['id'] for row in cursor.fetchall()}

    total_sales = sum(item['price_at_time'] for item in items) if items else 0
    app.logger.info(f"    Total sales: {total_sales}")

    if shipping:
        shipping_charged = shipping.get('shipping_charged', 0) or 0
        postage_cost     = shipping.get('postage_cost', 0) or 0
    else:
        shipping_charged = order.get('shipping_charged', 0) or 0
        postage_cost = 0

    tax_total  = order.get('tax_total', 0) or 0
    total_fees = sum(fee['amount'] or 0 for fee in fees) if fees else 0

    today = datetime.now().strftime('%Y-%m-%d')

    def post_line(post_from_code, post_to_code, amount_dollars, memo):
        if amount_dollars <= 0:
            return
        from_id = accounts.get(post_from_code)
        to_id   = accounts.get(post_to_code)
        if not from_id or not to_id:
            raise KeyError(f"Missing account code: {post_from_code} or {post_to_code}")
        amount_cents = int(round(amount_dollars * 100))
        cursor.execute('''
            INSERT INTO journal_entries_simple
                (transaction_date, description, source_type, source_id,
                 post_from, post_to, amount)
            VALUES (?, ?, 'order', ?, ?, ?, ?)
        ''', (today, f"Sale - Order {order_id}: {memo}",
              str(order_id), from_id, to_id, amount_cents))
        app.logger.info(f"    Posted {memo}: {post_from_code} -> {post_to_code} ${amount_dollars:.2f}")

    if total_sales > 0:
        post_line(debit_account_code, revenue_account_code, total_sales, 'Revenue')

    if shipping_charged > 0:
        post_line(debit_account_code, '4010', shipping_charged, 'Shipping revenue')

    if postage_cost > 0:
        post_line(debit_account_code, '5010', postage_cost, 'Postage')

    if tax_total > 0:
        post_line(debit_account_code, '2010', tax_total, 'Sales tax')

    if total_fees > 0:
        post_line(debit_account_code, '5020', total_fees, 'Processing fees')

    cursor.execute('UPDATE orders SET is_accounted = 1 WHERE id = ?', (order_id,))
    app.logger.info(f"    ✅ Order {order_id} journaled into journal_entries_simple")

# ==================== ACCOUNTING: RECONCILIATION UPLOAD ====================


@app.route('/api/accounting/gross-sales-by-quarter', methods=['GET'])
@login_required
@role_required(['admin'])
def gross_sales_by_quarter():
    """
    Gross sales per calendar quarter.

    Two figures per source:
      - journal:  from journal_entries_simple (revenue accounts)
      - bank:     from bank_transactions categorized to that revenue account
      - cash_purchases: from journal_entries_simple purchase rows (post_from 1017)

    cash_purchases are added to the bank-derived cash figure to approximate
    the total cash sales that occurred (cash that never reached the bank
    because it was spent on inventory purchases).
    """
    try:
        year = request.args.get('year', type=int) or datetime.now().year

        conn = get_db()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT id, code FROM accounts
            WHERE code IN ('4000','4001','4003','4090','4091','1017')
        """)
        acc_map = {row['code']: row['id'] for row in cursor.fetchall()}

        results = {}

        for q in (1, 2, 3, 4):
            month_start = (q - 1) * 3 + 1
            month_end = month_start + 2
            start = f"{year}-{month_start:02d}-01"
            if month_end == 12:
                end_dt = datetime(year + 1, 1, 1) - timedelta(days=1)
            else:
                end_dt = datetime(year, month_end + 1, 1) - timedelta(days=1)
            end = end_dt.strftime('%Y-%m-%d')

            totals = {
                'square': 0.0, 'cash': 0.0, 'paypal': 0.0, 'returns': 0.0,
                'in_store_undocumented': 0.0,
                'square_bank': 0.0, 'cash_bank': 0.0, 'paypal_bank': 0.0,
                'cash_purchases': 0.0,
            }

            # ---- Journal-derived revenue ----
            for code in ('4000', '4001', '4003', '4090', '4091'):
                acc_id = acc_map.get(code)
                if not acc_id:
                    continue

                if code == '4090':
                    cursor.execute("""
                        SELECT
                            COALESCE(SUM(CASE WHEN post_from = ? THEN amount ELSE 0 END), 0) AS debit_cents,
                            COALESCE(SUM(CASE WHEN post_to   = ? THEN amount ELSE 0 END), 0) AS credit_cents
                        FROM journal_entries_simple
                        WHERE (post_from = ? OR post_to = ?)
                          AND date(transaction_date) BETWEEN date(?) AND date(?)
                    """, (acc_id, acc_id, acc_id, acc_id, start, end))
                    row = cursor.fetchone()
                    totals['returns'] = round(
                        ((row['debit_cents'] or 0) - (row['credit_cents'] or 0)) / 100.0, 2
                    )
                else:
                    cursor.execute("""
                        SELECT
                            COALESCE(SUM(CASE WHEN post_to   = ? THEN amount ELSE 0 END), 0) AS credit_cents,
                            COALESCE(SUM(CASE WHEN post_from = ? THEN amount ELSE 0 END), 0) AS debit_cents
                        FROM journal_entries_simple
                        WHERE (post_from = ? OR post_to = ?)
                          AND date(transaction_date) BETWEEN date(?) AND date(?)
                    """, (acc_id, acc_id, acc_id, acc_id, start, end))
                    row = cursor.fetchone()
                    net = round(
                        ((row['credit_cents'] or 0) - (row['debit_cents'] or 0)) / 100.0, 2
                    )
                    if code == '4000': totals['square'] = net
                    elif code == '4001': totals['cash'] = net
                    elif code == '4003': totals['paypal'] = net
                    elif code == '4091': totals['in_store_undocumented'] = net

            # ---- Bank-derived revenue ----
            # bank_transactions.amount is stored in dollars.
            cursor.execute("""
                SELECT
                    COALESCE(SUM(CASE WHEN a2.code = '4000' THEN bt.amount ELSE 0 END), 0) AS square_bank,
                    COALESCE(SUM(CASE WHEN a2.code = '4003' THEN bt.amount ELSE 0 END), 0) AS paypal_bank,
                    COALESCE(SUM(CASE WHEN a2.code = '4001' THEN bt.amount ELSE 0 END), 0) AS cash_bank
                FROM bank_transactions bt
                JOIN accounts a2 ON a2.id = bt.post_to
                WHERE a2.code IN ('4000', '4001', '4003')
                  AND date(bt.transaction_date) BETWEEN date(?) AND date(?)
            """, (start, end))
            bank_row = cursor.fetchone()
            totals['square_bank'] = round(float(bank_row['square_bank'] or 0), 2)
            totals['paypal_bank'] = round(float(bank_row['paypal_bank'] or 0), 2)
            totals['cash_bank'] = round(float(bank_row['cash_bank'] or 0), 2)

            # ---- Cash purchases (journal_entries_simple, cents) ----
            cash_1017 = acc_map.get('1017')
            if cash_1017:
                cursor.execute("""
                    SELECT COALESCE(SUM(amount), 0) AS purchase_cents
                    FROM journal_entries_simple
                    WHERE source_type = 'purchase'
                      AND post_from = ?
                      AND date(transaction_date) BETWEEN date(?) AND date(?)
                """, (cash_1017, start, end))
                row = cursor.fetchone()
                totals['cash_purchases'] = round((row['purchase_cents'] or 0) / 100.0, 2)

            # ---- Net gross from journal ----
            net_gross = round(
                totals['square'] + totals['cash'] + totals['paypal']
                + totals['in_store_undocumented']
                - totals['returns'],
                2
            )

            # ---- Bank-derived gross (sanity figure) ----
            bank_derived_gross = round(
                totals['square_bank'] + totals['paypal_bank']
                + totals['cash_bank'] + totals['cash_purchases'],
                2
            )

            cursor.execute("""
                SELECT COUNT(*) AS n FROM journal_entries_simple
                WHERE date(transaction_date) BETWEEN date(?) AND date(?)
                  AND source_type IN ('order', 'record_backfill')
            """, (start, end))
            entry_count = cursor.fetchone()['n'] or 0

            results[f"Q{q}"] = {
                'quarter': f"Q{q}",
                'start': start,
                'end': end,
                **totals,
                'net_gross': net_gross,
                'bank_derived_gross': bank_derived_gross,
                'entry_count': entry_count,
            }

        conn.close()

        year_total = {
            'square': 0.0, 'cash': 0.0, 'paypal': 0.0, 'returns': 0.0,
            'in_store_undocumented': 0.0,
            'square_bank': 0.0, 'cash_bank': 0.0, 'paypal_bank': 0.0,
            'cash_purchases': 0.0,
            'net_gross': 0.0, 'bank_derived_gross': 0.0,
        }
        for qe in results.values():
            for k in year_total:
                year_total[k] = round(year_total[k] + qe.get(k, 0), 2)

        return jsonify({
            'status': 'success',
            'year': year,
            'quarters': results,
            'year_total': year_total,
        })

    except Exception as e:
        app.logger.error(f"Error in gross_sales_by_quarter: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/locations/<int:location_id>', methods=['PUT'])
@login_required
@role_required(['admin'])
def rename_location(location_id):
    """Rename a location.

    Request body:
        { "name": "RT" }

    Refuses if the new name would be empty or if the location does
    not exist. Allows renaming to the same name (no-op).
    """
    try:
        data = request.get_json()
        if data is None:
            return jsonify({'status': 'error', 'error': 'No data provided'}), 400

        new_name = (data.get('name') or '').strip()
        if not new_name:
            return jsonify({'status': 'error', 'error': 'name is required'}), 400

        conn = get_db()
        cursor = conn.cursor()

        cursor.execute('SELECT id, name FROM locations WHERE id = ?', (location_id,))
        loc = cursor.fetchone()
        if not loc:
            conn.close()
            return jsonify({'status': 'error', 'error': f'Location #{location_id} not found'}), 404

        try:
            cursor.execute(
                'UPDATE locations SET name = ? WHERE id = ?',
                (new_name, location_id)
            )
            conn.commit()
        except sqlite3.IntegrityError as ie:
            conn.close()
            return jsonify({
                'status': 'error',
                'error': f'Name conflict or constraint violation: {str(ie)}'
            }), 400

        cursor.execute('''
            SELECT l.id, l.name, l.parent_id, p.name AS parent_name
            FROM locations l
            LEFT JOIN locations p ON l.parent_id = p.id
            WHERE l.id = ?
        ''', (location_id,))
        row = cursor.fetchone()
        conn.close()

        return jsonify({
            'status': 'success',
            'location': {
                'id': row['id'],
                'name': row['name'],
                'parent_id': row['parent_id'],
                'parent_name': row['parent_name'],
                'display_name': build_location_display(row['parent_name'], row['name']),
            }
        })

    except Exception as e:
        app.logger.error(f"Error renaming location: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/accounting/reconcile/upload', methods=['POST'])
@login_required
@role_required(['admin'])
def accounting_upload_bank():
    """Upload a bank CSV and store transactions"""
    try:
        data = request.json
        bank_account_id = data.get('bank_account_id')
        transactions = data.get('transactions', [])
        
        if not bank_account_id or not transactions:
            return jsonify({'status': 'error', 'error': 'Missing bank_account_id or transactions'}), 400
        
        conn = get_db()
        cursor = conn.cursor()
        inserted = 0
        skipped = 0
        
        for tx in transactions:
            date_val = tx.get('Date') or tx.get('date') or tx.get('Transaction Date')
            amount_val = tx.get('Amount') or tx.get('amount') or tx.get('Deposit') or tx.get('Withdrawal')
            description = tx.get('Description') or tx.get('description') or tx.get('Memo') or ''
            external_id = tx.get('Transaction ID') or tx.get('transaction_id') or tx.get('ID') or None
            
            if not date_val or not amount_val:
                continue
            
            try:
                amount_clean = str(amount_val).replace('$', '').replace(',', '').strip()
                amount_cents = int(round(float(amount_clean) * 100))
            except:
                continue
            
            try:
                if isinstance(date_val, str) and '/' in date_val:
                    parts = date_val.split('/')
                    if len(parts) == 3:
                        m, d, y = parts
                        if len(y) == 2:
                            y = '20' + y
                        date_obj = datetime.strptime(f"{y}-{m}-{d}", '%Y-%m-%d')
                    else:
                        continue
                else:
                    date_obj = datetime.strptime(date_val.split('T')[0], '%Y-%m-%d')
                date_str = date_obj.strftime('%Y-%m-%d')
            except:
                continue
            
            if external_id:
                cursor.execute('SELECT id FROM bank_transactions WHERE external_id = ?', (external_id,))
                if cursor.fetchone():
                    skipped += 1
                    continue
            else:
                cursor.execute('''
                    SELECT id FROM bank_transactions 
                    WHERE bank_account_id = ? AND transaction_date = ? AND amount = ? AND description = ?
                ''', (bank_account_id, date_str, amount_cents, description[:100]))
                if cursor.fetchone():
                    skipped += 1
                    continue
            
            cursor.execute('''
                INSERT INTO bank_transactions (bank_account_id, transaction_date, amount, description, external_id)
                VALUES (?, ?, ?, ?, ?)
            ''', (bank_account_id, date_str, amount_cents, description[:255], external_id))
            inserted += 1
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'inserted': inserted,
            'skipped': skipped
        })
    except Exception as e:
        app.logger.error(f"Upload error: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

# ==================== ACCOUNTING: RECONCILIATION STATUS ====================

@app.route('/api/accounting/reconcile/status', methods=['GET'])
@login_required
@role_required(['admin'])
def accounting_reconcile_status():
    """Get expected payments, bank deposits, and unmatched items"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT p.id as payment_id, p.order_id, p.transaction_date as date, p.gross_amount as amount,
                   CASE WHEN rm.id IS NOT NULL THEN 'matched' ELSE 'pending' END as status
            FROM payments p
            LEFT JOIN reconciliation_matches rm ON rm.source_type = 'payment' AND rm.source_id = p.id
            ORDER BY p.transaction_date DESC
        ''')
        expected = cursor.fetchall()
        expected_list = [{
            'payment_id': row['payment_id'],
            'order_id': row['order_id'],
            'date': row['date'],
            'amount': row['amount'] / 100.0,
            'status': row['status']
        } for row in expected]
        
        cursor.execute('''
            SELECT bt.id, bt.transaction_date as date, bt.amount, bt.description,
                   CASE WHEN rm.id IS NOT NULL THEN 'matched' ELSE 'unmatched' END as status
            FROM bank_transactions bt
            LEFT JOIN reconciliation_matches rm ON rm.bank_transaction_id = bt.id
            WHERE bt.amount > 0
            ORDER BY bt.transaction_date DESC
        ''')
        deposits = cursor.fetchall()
        deposits_list = [{
            'id': row['id'],
            'date': row['date'],
            'amount': row['amount'] / 100.0,
            'description': row['description'],
            'matched': row['status'] == 'matched'
        } for row in deposits]
        
        unmatched = []
        cursor.execute('''
            SELECT p.id, p.transaction_date, p.gross_amount, 'payment' as type, p.order_id
            FROM payments p
            LEFT JOIN reconciliation_matches rm ON rm.source_type = 'payment' AND rm.source_id = p.id
            WHERE rm.id IS NULL
        ''')
        for row in cursor.fetchall():
            unmatched.append({
                'id': row['id'],
                'type': 'payment',
                'date': row['transaction_date'],
                'amount': row['gross_amount'] / 100.0
            })
        cursor.execute('''
            SELECT bt.id, bt.transaction_date, bt.amount, 'deposit' as type
            FROM bank_transactions bt
            LEFT JOIN reconciliation_matches rm ON rm.bank_transaction_id = bt.id
            WHERE rm.id IS NULL AND bt.amount > 0
        ''')
        for row in cursor.fetchall():
            unmatched.append({
                'id': row['id'],
                'type': 'deposit',
                'date': row['transaction_date'],
                'amount': row['amount'] / 100.0
            })
        
        conn.close()
        
        return jsonify({
            'status': 'success',
            'expected': expected_list,
            'deposits': deposits_list,
            'unmatched': unmatched
        })
    except Exception as e:
        app.logger.error(f"Reconciliation status error: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

# ==================== ACCOUNTING: AUTO-MATCH ====================

@app.route('/api/accounting/reconcile/auto-match', methods=['POST'])
@login_required
@role_required(['admin'])
def accounting_auto_match():
    """Attempt to automatically match expected payments with bank deposits"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT p.id, p.transaction_date, p.gross_amount
            FROM payments p
            LEFT JOIN reconciliation_matches rm ON rm.source_type = 'payment' AND rm.source_id = p.id
            WHERE rm.id IS NULL
        ''')
        payments = cursor.fetchall()
        
        cursor.execute('''
            SELECT bt.id, bt.transaction_date, bt.amount
            FROM bank_transactions bt
            LEFT JOIN reconciliation_matches rm ON rm.bank_transaction_id = bt.id
            WHERE rm.id IS NULL AND bt.amount > 0
        ''')
        deposits = cursor.fetchall()
        
        matched_count = 0
        for pay in payments:
            pay_date = datetime.strptime(pay['transaction_date'], '%Y-%m-%d')
            pay_amount = pay['gross_amount']
            for dep in deposits:
                dep_date = datetime.strptime(dep['transaction_date'], '%Y-%m-%d')
                delta = abs((pay_date - dep_date).days)
                if delta <= 3 and dep['amount'] == pay_amount:
                    cursor.execute('''
                        INSERT INTO reconciliation_matches (bank_transaction_id, source_type, source_id, matched_amount)
                        VALUES (?, ?, ?, ?)
                    ''', (dep['id'], 'payment', pay['id'], pay_amount))
                    matched_count += 1
                    deposits = [d for d in deposits if d['id'] != dep['id']]
                    break
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'matched': matched_count
        })
    except Exception as e:
        app.logger.error(f"Auto-match error: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500



@app.route('/api/accounting/reports', methods=['GET'])
@login_required
@role_required(['admin'])
def accounting_reports():
    """
    Generate financial reports directly from bank_transactions.
    
    Query params:
        type: pll, balance-sheet
        date_from: YYYY-MM-DD (optional)
        date_to: YYYY-MM-DD (optional)
        group_by_month: true/false (optional, defaults to false)
    """
    try:
        report_type = request.args.get('type', 'pll')
        date_from = request.args.get('date_from')
        date_to = request.args.get('date_to')
        group_by_month = request.args.get('group_by_month', 'false').lower() == 'true'
        
        conn = get_db()
        cursor = conn.cursor()
        
        if report_type == 'pll':
            query = '''
                SELECT 
                    a.type,
                    a.code,
                    a.name,
                    SUM(bt.amount) AS balance
                FROM bank_transactions bt
                JOIN accounts a ON bt.post_to = a.id
                WHERE a.type IN ('revenue', 'expense')
            '''
            params = []
            
            if date_from:
                query += ' AND bt.transaction_date >= ?'
                params.append(date_from)
            if date_to:
                query += ' AND bt.transaction_date <= ?'
                params.append(date_to)
            
            query += ' GROUP BY a.id, a.code, a.name, a.type ORDER BY a.type DESC, a.code'
            
            cursor.execute(query, params)
            rows = cursor.fetchall()
            conn.close()
            
            total_revenue = 0
            total_expenses = 0
            report_data = []
            
            for row in rows:
                balance = row['balance'] or 0
                if row['type'] == 'revenue':
                    total_revenue += balance
                elif row['type'] == 'expense':
                    total_expenses += balance
                
                report_data.append({
                    'Account': f"{row['code']} - {row['name']}",
                    'Balance': balance
                })
            
            net_profit = total_revenue + total_expenses
            summary = f"Total Revenue: ${total_revenue:.2f} | Total Expenses: ${abs(total_expenses):.2f} | Net Profit: ${net_profit:.2f}"
            
            return jsonify({
                'status': 'success',
                'report': report_data,
                'summary': summary,
                'type': report_type,
                'source': 'bank_transactions'
            })
        
        elif report_type == 'balance-sheet':
            query = '''
                SELECT 
                    a.type,
                    a.code,
                    a.name,
                    COALESCE(SUM(
                        CASE 
                            WHEN bt.post_to = a.id THEN bt.amount
                            WHEN bt.post_from = a.id THEN -bt.amount
                            ELSE 0
                        END
                    ), 0) AS balance
                FROM accounts a
                LEFT JOIN bank_transactions bt ON bt.post_to = a.id OR bt.post_from = a.id
                WHERE a.type IN ('asset', 'liability', 'equity')
                GROUP BY a.id, a.code, a.name, a.type
                HAVING ABS(COALESCE(SUM(
                    CASE 
                        WHEN bt.post_to = a.id THEN bt.amount
                        WHEN bt.post_from = a.id THEN -bt.amount
                        ELSE 0
                    END
                ), 0)) > 0.01
                ORDER BY a.type, a.code
            '''
            
            cursor.execute(query)
            rows = cursor.fetchall()
            conn.close()
            
            report_data = []
            total_assets = 0
            total_liabilities = 0
            total_equity = 0
            
            for row in rows:
                balance = row['balance'] or 0
                if row['type'] == 'asset':
                    total_assets += balance
                elif row['type'] == 'liability':
                    total_liabilities += balance
                elif row['type'] == 'equity':
                    total_equity += balance
                
                report_data.append({
                    'Account': f"{row['code']} - {row['name']}",
                    'Balance': balance,
                    'Type': row['type']
                })
            
            summary = f"Total Assets: ${total_assets:.2f} | Total Liabilities: ${total_liabilities:.2f} | Total Equity: ${total_equity:.2f}"
            
            return jsonify({
                'status': 'success',
                'report': report_data,
                'summary': summary,
                'type': report_type,
                'source': 'bank_transactions'
            })
        
        else:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Invalid report type'}), 400
        
    except Exception as e:
        app.logger.error(f"Report error: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/accounting/balances', methods=['GET'])
@login_required
@role_required(['admin'])
def get_balances():
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT 
                a.code,
                a.name,
                COALESCE(SUM(
                    CASE 
                        WHEN bt.post_to = a.id THEN bt.amount
                        WHEN bt.post_from = a.id THEN -bt.amount
                        ELSE 0
                    END
                ), 0) AS balance
            FROM accounts a
            LEFT JOIN bank_transactions bt 
                ON bt.post_from = a.id OR bt.post_to = a.id
            WHERE a.id IN (
                1,
                21,
                (SELECT id FROM accounts WHERE code = '1015'),
                (SELECT id FROM accounts WHERE code = '1017')
            )
            GROUP BY a.id, a.code, a.name
            ORDER BY a.code
        ''')
        
        rows = cursor.fetchall()
        balances = []
        for row in rows:
            balances.append({
                'code': row['code'],
                'name': row['name'],
                'balance': row['balance'] / 100.0 if row['balance'] else 0.0
            })
        conn.close()
        
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('''
            SELECT 
                SUM(CASE 
                    WHEN bt.post_to = 53 THEN -bt.amount 
                    WHEN bt.post_from = 53 THEN bt.amount 
                    ELSE 0 
                END) AS private_account_balance
            FROM bank_transactions bt
            WHERE bt.post_from = 53 OR bt.post_to = 53
        ''')
        
        row = cursor.fetchone()
        conn.close()
        
        balances.append({
            'code': '1016',
            'name': 'Private Account - Owner',
            'balance': row['private_account_balance'] if row and row['private_account_balance'] is not None else 0
        })
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT 
                (
                    COALESCE((SELECT SUM(ABS(amount)) FROM bank_transactions WHERE post_to = 52 AND amount < 0), 0) -
                    COALESCE((SELECT SUM(amount) FROM journal_entries_simple WHERE post_from = 51 AND post_to = 52 AND source_type = 'manual'), 0)
                ) AS prepaid_rent_balance
        ''')
        
        prepaid_row = cursor.fetchone()
        conn.close()
        
        prepaid_balance = prepaid_row['prepaid_rent_balance'] if prepaid_row else 0
        
        balances.append({
            'code': '1055',
            'name': 'Prepaid Rent',
            'balance': prepaid_balance
        })
        
        return jsonify({
            'status': 'success',
            'balances': balances
        })
        
    except Exception as e:
        app.logger.error(f"Error in get_balances: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500



# ===== SINGLE TRANSACTION ASSIGN =====

@app.route('/api/accounting/bank/assign-single', methods=['POST'])
@login_required
@role_required(['admin'])
def bank_assign_single():
    try:
        data = request.json
        transaction_id = data.get('transaction_id')
        post_to = data.get('post_to')
        
        if not transaction_id or not post_to:
            return jsonify({'status': 'error', 'error': 'transaction_id and post_to required'}), 400
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT id, post_to FROM bank_transactions WHERE id = ?', (transaction_id,))
        tx = cursor.fetchone()
        if not tx:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Transaction not found'}), 404
        
        if tx['post_to'] is not None:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Transaction already posted'}), 400
        
        cursor.execute('SELECT name FROM accounts WHERE id = ?', (post_to,))
        account = cursor.fetchone()
        account_name = account['name'] if account else None
        
        cursor.execute('UPDATE bank_transactions SET post_to = ? WHERE id = ?', (post_to, transaction_id))
        conn.commit()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'message': 'Transaction assigned successfully',
            'account_name': account_name
        })
        
    except Exception as e:
        app.logger.error(f"Error in bank_assign_single: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


# ===== BULK ASSIGN =====

@app.route('/api/accounting/bank/bulk-assign', methods=['POST'])
@login_required
@role_required(['admin'])
def bank_bulk_assign():
    try:
        data = request.json
        updates = data.get('updates', [])
        
        if not updates:
            return jsonify({'status': 'error', 'error': 'No updates provided'}), 400
        
        conn = get_db()
        cursor = conn.cursor()
        processed = 0
        errors = []
        
        for update in updates:
            transaction_id = update.get('transaction_id')
            post_to = update.get('post_to')
            
            if not transaction_id or not post_to:
                errors.append(f"Missing data for transaction {transaction_id}")
                continue
            
            cursor.execute('SELECT post_to FROM bank_transactions WHERE id = ?', (transaction_id,))
            tx = cursor.fetchone()
            if not tx:
                errors.append(f"Transaction {transaction_id} not found")
                continue
            
            if tx['post_to'] is not None:
                errors.append(f"Transaction {transaction_id} already posted")
                continue
            
            cursor.execute('UPDATE bank_transactions SET post_to = ? WHERE id = ?', (post_to, transaction_id))
            if cursor.rowcount > 0:
                processed += 1
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'processed': processed,
            'errors': errors,
            'message': f'Assigned {processed} transactions'
        })
        
    except Exception as e:
        app.logger.error(f"Error in bank_bulk_assign: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


def get_plaid_client():
    """Initialize Plaid client using environment credentials."""
    client_id = os.environ.get('PLAID_CLIENT_ID')
    secret = os.environ.get('PLAID_SECRET')
    env = os.environ.get('PLAID_ENV', 'sandbox')
    if not client_id or not secret:
        raise Exception("PLAID_CLIENT_ID or PLAID_SECRET not configured")
    host = plaid.Environment.Production if env == 'production' else plaid.Environment.Sandbox
    configuration = plaid.Configuration(host=host, api_key={'clientId': client_id, 'secret': secret})
    api_client = plaid.ApiClient(configuration)
    return plaid_api.PlaidApi(api_client)

def get_plaid_access_token():
    """Retrieve stored access token from app_config."""
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT config_value FROM app_config WHERE config_key = 'plaid_access_token'")
    row = cursor.fetchone()
    conn.close()
    return row['config_value'] if row else None

def set_plaid_access_token(token, item_id=None, institution_name=None):
    """Store access token and related info in app_config."""
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("INSERT OR IGNORE INTO app_config (config_key, config_value) VALUES ('plaid_access_token', '')")
    cursor.execute("INSERT OR IGNORE INTO app_config (config_key, config_value) VALUES ('plaid_item_id', '')")
    cursor.execute("INSERT OR IGNORE INTO app_config (config_key, config_value) VALUES ('plaid_institution_name', '')")
    cursor.execute("UPDATE app_config SET config_value = ? WHERE config_key = 'plaid_access_token'", (token,))
    if item_id:
        cursor.execute("UPDATE app_config SET config_value = ? WHERE config_key = 'plaid_item_id'", (item_id,))
    if institution_name:
        cursor.execute("UPDATE app_config SET config_value = ? WHERE config_key = 'plaid_institution_name'", (institution_name,))
    conn.commit()
    conn.close()

# ===== CATEGORISATION RULES FUNCTIONS =====

def get_categorisation_rules(active_only=True):
    conn = get_db()
    cursor = conn.cursor()
    query = 'SELECT * FROM categorisation_rules'
    if active_only:
        query += ' WHERE active = 1'
    cursor.execute(query)
    rules = cursor.fetchall()
    conn.close()
    return rules

def apply_rule(rule_id, dry_run=False):
    """Apply a single rule to unprocessed bank transactions."""
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM categorisation_rules WHERE id = ?', (rule_id,))
    rule = cursor.fetchone()
    if not rule:
        raise Exception("Rule not found")

    pattern = rule['pattern'].upper()
    account_id = rule['account_id']

    cursor.execute('''
        SELECT id, transaction_date, amount, description
        FROM bank_transactions
        WHERE processed = 0 AND amount > 0
    ''')
    transactions = cursor.fetchall()

    matched = []
    for tx in transactions:
        desc = tx['description'].upper()
        if pattern in desc:
            matched.append(dict(tx))

    if dry_run:
        conn.close()
        return {'transactions': matched, 'count': len(matched)}

    processed_count = 0
    cash_id = get_cash_account_id('historic')
    for tx in matched:
        amount_cents = int(round(tx['amount'] * 100))
        cursor.execute('''
            INSERT INTO journal_entries (transaction_date, description, source_type, source_id)
            VALUES (?, ?, ?, ?)
        ''', (tx['transaction_date'], f"Bank expense: {tx['description']}", 'historic', str(tx['id'])))
        entry_id = cursor.lastrowid

        cursor.execute('''
            INSERT INTO journal_lines (journal_entry_id, account_id, debit_amount, credit_amount)
            VALUES (?, ?, ?, ?)
        ''', (entry_id, account_id, amount_cents, 0))

        cursor.execute('''
            INSERT INTO journal_lines (journal_entry_id, account_id, debit_amount, credit_amount)
            VALUES (?, ?, ?, ?)
        ''', (entry_id, cash_id, 0, amount_cents))

        cursor.execute('UPDATE bank_transactions SET processed = 1 WHERE id = ?', (tx['id'],))
        processed_count += 1

    conn.commit()
    conn.close()
    return {'transactions': matched, 'count': processed_count}

 

def fetch_bank_transactions(date_from=None, date_to=None):
    """Fetch transactions using stored access token."""
    access_token = get_plaid_access_token()
    if not access_token:
        raise Exception("No Plaid access token found. Please connect your bank account.")

    client = get_plaid_client()
    if not client:
        raise Exception("Plaid client not initialized")

    if not date_to:
        end_date = datetime.now().date()
    else:
        end_date = datetime.strptime(date_to, '%Y-%m-%d').date()

    if not date_from:
        start_date = end_date - timedelta(days=730)
    else:
        start_date = datetime.strptime(date_from, '%Y-%m-%d').date()

    request = TransactionsGetRequest(
        access_token=access_token,
        start_date=start_date,
        end_date=end_date,
        options=TransactionsGetRequestOptions(count=500, offset=0)
    )
    response = client.transactions_get(request)
    transactions = response['transactions']
    
    result = []
    for tx in transactions:
        result.append({
            'id': tx['transaction_id'],
            'date': tx['date'],
            'amount': tx['amount'],
            'description': tx.get('name', ''),
            'category': tx.get('category', [''])[0] if tx.get('category') else '',
            'pending': tx.get('pending', False),
            'status': 'pending' if tx.get('pending', False) else 'posted'
        })
    return result

@app.route('/api/accounting/bank-transactions', methods=['GET'])
@login_required
@role_required(['admin'])
def accounting_get_bank_transactions():
    try:
        search = request.args.get('search', '').strip()
        unprocessed_only = request.args.get('unprocessed_only', 'false').lower() == 'true'
        source_type = request.args.get('source_type')
        if source_type == 'all':
            source_type = None

        transactions = get_transactions_matching_filter(search, unprocessed_only, source_type)
        total = len(transactions)
        unprocessed_count = len([tx for tx in transactions if not tx['processed']])

        return jsonify({
            'status': 'success',
            'transactions': transactions,
            'total': total,
            'total_count': total,
            'unprocessed_count': unprocessed_count
        })
    except Exception as e:
        app.logger.error(f"Error fetching bank transactions: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

 
# ==================== DISCOGS ORDER ENDPOINTS ====================

@app.route('/api/discogs/orders', methods=['GET'])
def get_discogs_orders():
    """
    Get orders from Discogs API.

    Self-contained: no external helpers. Parses PigStyle IDs from
    condition_comments AND comments (plus fallbacks), and looks up
    record_status_id inline for each item.

    The PigStyle ID is currently written into condition_comments by
    create_discogs_listing_single. It is intended to move to the listing
    comments field. We parse both, so this works either way.
    """
    try:
        import re
        import html as _html

        TOKEN = os.environ.get('DISCOGS_USER_TOKEN')
        if not TOKEN:
            return jsonify({
                'status': 'error',
                'error': 'Discogs token not configured'
            }), 500

        status = request.args.get('status')
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 50, type=int)
        fetch_all = request.args.get('all', 'false').lower() == 'true'

        handler = DiscogsHandler(TOKEN)

        if fetch_all:
            orders = handler.get_all_orders(status=status)
            pagination = {
                'page': 1,
                'per_page': len(orders),
                'pages': 1,
                'items': len(orders)
            }
        else:
            result = handler.get_orders(status=status, page=page, per_page=per_page)
            if not result['success']:
                return jsonify({
                    'status': 'error',
                    'error': result.get('error', 'Failed to fetch orders')
                }), 500
            orders = result['orders']
            pagination = result['pagination']

        # --- Inline enrichment: parse PigStyle ID + look up status ---
        pigstyle_re = re.compile(r'\[\s*PIGSTYLE\s+ID\s*:\s*(\d+)\s*\]', re.IGNORECASE)

        conn = get_db()
        cursor = conn.cursor()
        try:
            for order in orders:
                for item in (order.get('items') or []):
                    # Gather every candidate string that might hold the tag.
                    candidates = []
                    for key in ('condition_comments', 'comments', 'notes', 'private_comments'):
                        v = item.get(key)
                        if v:
                            candidates.append(v if isinstance(v, str) else str(v))
                    listing = item.get('listing') or {}
                    for key in ('comments', 'notes', 'listing_comments'):
                        v = listing.get(key)
                        if v:
                            candidates.append(v if isinstance(v, str) else str(v))
                    for key in ('description', 'release_description'):
                        v = item.get(key)
                        if v:
                            candidates.append(v if isinstance(v, str) else str(v))
                    release = item.get('release') or {}
                    v = release.get('description')
                    if v:
                        candidates.append(v if isinstance(v, str) else str(v))

                    pid = None
                    for s in candidates:
                        m = pigstyle_re.search(_html.unescape(s))
                        if m:
                            pid = int(m.group(1))
                            break

                    item['pigstyle_id'] = pid
                    item['record_status_id'] = None
                    if pid is not None:
                        cursor.execute(
                            'SELECT status_id FROM records WHERE id = ?', (pid,)
                        )
                        row = cursor.fetchone()
                        if row:
                            item['record_status_id'] = row['status_id']
        finally:
            conn.close()

        return jsonify({
            'status': 'success',
            'orders': orders,
            'total': len(orders),
            'pagination': pagination
        })

    except Exception as e:
        app.logger.error(f"Error fetching Discogs orders: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({
            'status': 'error',
            'error': str(e)
        }), 500


@app.route('/api/discogs/orders/<order_id>', methods=['GET'])
@login_required
@role_required(['admin'])
def get_discogs_order_detail(order_id):
    """
    Get detailed information for a specific Discogs order.

    Self-contained: no external helpers. Parses PigStyle IDs from
    condition_comments AND comments (plus fallbacks), and looks up
    record_status_id inline for each item.

    For each item, attaches:
      - pigstyle_id       : integer PigStyle ID parsed from condition_comments
                            or comments, or None
      - record_status_id  : current records.status_id, or None
    """
    try:
        import re
        import html as _html

        TOKEN = os.environ.get('DISCOGS_USER_TOKEN')
        if not TOKEN:
            return jsonify({
                'status': 'error',
                'error': 'Discogs token not configured'
            }), 500

        handler = DiscogsHandler(TOKEN)
        result = handler.get_order_details(order_id)

        if not result['success']:
            return jsonify({
                'status': 'error',
                'error': result.get('error', 'Failed to fetch order')
            }), 500

        order = result['order']
        items = order.get('items') or []

        # --- Inline enrichment: parse PigStyle ID + look up status ---
        pigstyle_re = re.compile(r'\[\s*PIGSTYLE\s+ID\s*:\s*(\d+)\s*\]', re.IGNORECASE)

        conn = get_db()
        cursor = conn.cursor()
        try:
            for item in items:
                # Gather every candidate string that might hold the tag.
                candidates = []
                for key in ('condition_comments', 'comments', 'notes', 'private_comments'):
                    v = item.get(key)
                    if v:
                        candidates.append(v if isinstance(v, str) else str(v))
                listing = item.get('listing') or {}
                for key in ('comments', 'notes', 'listing_comments'):
                    v = listing.get(key)
                    if v:
                        candidates.append(v if isinstance(v, str) else str(v))
                for key in ('description', 'release_description'):
                    v = item.get(key)
                    if v:
                        candidates.append(v if isinstance(v, str) else str(v))
                release = item.get('release') or {}
                v = release.get('description')
                if v:
                    candidates.append(v if isinstance(v, str) else str(v))

                pid = None
                for s in candidates:
                    m = pigstyle_re.search(_html.unescape(s))
                    if m:
                        pid = int(m.group(1))
                        break

                item['pigstyle_id'] = pid
                item['record_status_id'] = None
                if pid is not None:
                    cursor.execute(
                        'SELECT status_id FROM records WHERE id = ?', (pid,)
                    )
                    row = cursor.fetchone()
                    if row:
                        item['record_status_id'] = row['status_id']
        finally:
            conn.close()

        return jsonify({
            'status': 'success',
            'order': order
        })

    except Exception as e:
        app.logger.error(f"Error fetching Discogs order detail: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({
            'status': 'error',
            'error': str(e)
        }), 500



@app.route('/api/records/mark-sold-on-discogs', methods=['POST'])
@login_required
@role_required(['admin'])
def mark_sold_on_discogs():
    """
    Mark a record as sold on Discogs. Works regardless of Discogs order state.
    """
    try:
        data = request.json or {}
        record_id = data.get('record_id')
        sale_price = data.get('sale_price')  # optional

        if not record_id:
            return jsonify({'status': 'error', 'error': 'record_id is required'}), 400

        conn = get_db()
        cursor = conn.cursor()

        cursor.execute('SELECT id, artist, title, status_id FROM records WHERE id = ?', (record_id,))
        record = cursor.fetchone()

        if not record:
            conn.close()
            return jsonify({'status': 'error', 'error': f'Record #{record_id} not found'}), 404

        # 3 = sold, 4 = sold_on_discogs, 5 = sold online — all terminal
        if record['status_id'] in (3, 4, 5):
            conn.close()
            return jsonify({
                'status': 'error',
                'error': f'Record #{record_id} is already sold (status_id: {record["status_id"]})'
            }), 400

        if sale_price is not None:
            cursor.execute('''
                UPDATE records
                SET status_id = 4,
                    actual_sale_price = ?,
                    date_sold = CURRENT_DATE
                WHERE id = ?
            ''', (sale_price, record_id))
        else:
            cursor.execute('''
                UPDATE records
                SET status_id = 4,
                    date_sold = CURRENT_DATE
                WHERE id = ?
            ''', (record_id,))

        conn.commit()

        cursor.execute('''
            SELECT id, artist, title, status_id, actual_sale_price, date_sold
            FROM records WHERE id = ?
        ''', (record_id,))
        updated = cursor.fetchone()
        conn.close()

        app.logger.info(f"✅ Record #{record_id} marked as sold_on_discogs")

        return jsonify({
            'status': 'success',
            'message': f'Record #{record_id} marked as sold on Discogs',
            'record': {
                'id': updated['id'],
                'artist': updated['artist'],
                'title': updated['title'],
                'status_id': updated['status_id'],
                'actual_sale_price': float(updated['actual_sale_price']) if updated['actual_sale_price'] else None,
                'date_sold': updated['date_sold']
            }
        })

    except Exception as e:
        app.logger.error(f"Error marking record as sold on Discogs: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/accounting/manual-entries', methods=['GET'])
@login_required
@role_required(['admin'])
def accounting_manual_entries():
    """
    Fetch all manual journal entries from journal_entries_simple.

    Query params (optional):
        date_from     YYYY-MM-DD, inclusive lower bound
        date_to       YYYY-MM-DD, inclusive upper bound
        limit         default 5000
    """
    try:
        date_from = request.args.get('date_from')
        date_to = request.args.get('date_to')
        limit = request.args.get('limit', 5000, type=int)

        conn = get_db()
        cursor = conn.cursor()

        query = '''
            SELECT 
                jes.id,
                jes.transaction_date,
                jes.description,
                jes.source_type,
                jes.source_id,
                jes.post_from,
                jes.post_to,
                jes.amount,
                jes.created_at,
                af.code AS post_from_code,
                af.name AS post_from_name,
                at.code AS post_to_code,
                at.name AS post_to_name
            FROM journal_entries_simple jes
            LEFT JOIN accounts af ON af.id = jes.post_from
            LEFT JOIN accounts at ON at.id = jes.post_to
            WHERE jes.source_type = 'manual'
        '''
        params = []

        if date_from:
            query += ' AND date(jes.transaction_date) >= date(?)'
            params.append(date_from)
        if date_to:
            query += ' AND date(jes.transaction_date) <= date(?)'
            params.append(date_to)

        query += ' ORDER BY jes.transaction_date DESC, jes.id DESC LIMIT ?'
        params.append(limit)

        cursor.execute(query, params)
        rows = cursor.fetchall()
        conn.close()

        entries = []
        for row in rows:
            entries.append({
                'id': row['id'],
                'transaction_date': row['transaction_date'],
                'description': row['description'] or '',
                'source_type': row['source_type'],
                'source_id': row['source_id'],
                'post_from': row['post_from'],
                'post_to': row['post_to'],
                'amount': row['amount'],          # cents, signed
                'created_at': row['created_at'],
                'post_from_code': row['post_from_code'],
                'post_from_name': row['post_from_name'],
                'post_to_code': row['post_to_code'],
                'post_to_name': row['post_to_name']
            })

        return jsonify({
            'status': 'success',
            'entries': entries,
            'count': len(entries)
        })

    except Exception as e:
        app.logger.error(f"Error fetching manual entries: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500
 
@app.route('/api/accounting/bank-transactions/<int:transaction_id>/unpost', methods=['PUT'])
@login_required
@role_required(['admin'])
def unpost_bank_transaction(transaction_id):
    """Unpost a bank transaction by setting post_to = NULL"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT id, post_to FROM bank_transactions WHERE id = ?', (transaction_id,))
        transaction = cursor.fetchone()
        
        if not transaction:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Transaction not found'}), 404
        
        cursor.execute('''
            SELECT id FROM journal_entries 
            WHERE source_type = 'bank_transaction' AND source_id = ?
        ''', (str(transaction_id),))
        
        journal_entry = cursor.fetchone()
        
        if journal_entry:
            cursor.execute('DELETE FROM journal_lines WHERE journal_entry_id = ?', (journal_entry['id'],))
            cursor.execute('DELETE FROM journal_entries WHERE id = ?', (journal_entry['id'],))
        
        cursor.execute('''
            UPDATE bank_transactions 
            SET post_to = NULL 
            WHERE id = ?
        ''', (transaction_id,))
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'message': f'Transaction #{transaction_id} unposted successfully'
        })
        
    except Exception as e:
        app.logger.error(f"Error unposting bank transaction: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/accounting/journal/<int:entry_id>', methods=['DELETE'])
@login_required
@role_required(['admin'])
def delete_journal_entry(entry_id):
    """Delete a journal entry"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT id, source_type, source_id FROM journal_entries WHERE id = ?', (entry_id,))
        entry = cursor.fetchone()
        
        if not entry:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Journal entry not found'}), 404
        
        if entry['source_type'] == 'bank_transaction':
            transaction_id = int(entry['source_id'])
            cursor.execute('UPDATE bank_transactions SET post_to = NULL, processed = 0 WHERE id = ?', (transaction_id,))
        
        cursor.execute('DELETE FROM journal_lines WHERE journal_entry_id = ?', (entry_id,))
        cursor.execute('DELETE FROM journal_entries WHERE id = ?', (entry_id,))
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'message': f'Journal entry #{entry_id} deleted successfully'
        })
        
    except Exception as e:
        app.logger.error(f"Error deleting journal entry: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500
 

 
@app.route('/api/accounting/account-transactions', methods=['GET'])
@login_required
@role_required(['admin'])
def accounting_get_account_transactions():
    """
    Get all journal lines for a specific account with pagination.
    """
    try:
        account_id = request.args.get('account_id', type=int)
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 20, type=int)
        date_from = request.args.get('date_from')
        date_to = request.args.get('date_to')
        offset = (page - 1) * per_page

        if not account_id:
            return jsonify({'status': 'error', 'error': 'account_id is required'}), 400

        conn = get_db()
        cursor = conn.cursor()

        cursor.execute('SELECT id, code, name, type FROM accounts WHERE id = ?', (account_id,))
        account = cursor.fetchone()
        if not account:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Account not found'}), 404

        query = '''
            SELECT 
                jl.id,
                jl.journal_entry_id,
                jl.account_id,
                jl.debit_amount,
                jl.credit_amount,
                je.transaction_date,
                je.description as journal_description,
                je.source_type,
                je.source_id,
                a.code as account_code,
                a.name as account_name
            FROM journal_lines jl
            JOIN journal_entries je ON jl.journal_entry_id = je.id
            JOIN accounts a ON jl.account_id = a.id
            WHERE jl.account_id = ?
        '''
        params = [account_id]

        if date_from:
            query += ' AND date(je.transaction_date) >= date(?)'
            params.append(date_from)
        if date_to:
            query += ' AND date(je.transaction_date) <= date(?)'
            params.append(date_to)

        count_query = '''
            SELECT COUNT(*) as total
            FROM journal_lines jl
            JOIN journal_entries je ON jl.journal_entry_id = je.id
            WHERE jl.account_id = ?
        '''
        count_params = [account_id]
        if date_from:
            count_query += ' AND date(je.transaction_date) >= date(?)'
            count_params.append(date_from)
        if date_to:
            count_query += ' AND date(je.transaction_date) <= date(?)'
            count_params.append(date_to)
            
        cursor.execute(count_query, count_params)
        result = cursor.fetchone()
        total = result['total'] if result else 0

        query += ' ORDER BY je.transaction_date DESC, je.id DESC LIMIT ? OFFSET ?'
        params.extend([per_page, offset])
        cursor.execute(query, params)
        rows = cursor.fetchall()

        balance_query = '''
            SELECT 
                COALESCE(SUM(jl.debit_amount - jl.credit_amount), 0) as balance
            FROM journal_lines jl
            JOIN journal_entries je ON jl.journal_entry_id = je.id
            WHERE jl.account_id = ?
        '''
        balance_params = [account_id]
        if date_from:
            balance_query += ' AND date(je.transaction_date) >= date(?)'
            balance_params.append(date_from)
        if date_to:
            balance_query += ' AND date(je.transaction_date) <= date(?)'
            balance_params.append(date_to)

        cursor.execute(balance_query, balance_params)
        balance_row = cursor.fetchone()
        balance = balance_row['balance'] / 100.0 if balance_row and balance_row['balance'] is not None else 0

        transactions = []
        for row in rows:
            row_dict = dict(row) if row else {}
            
            debit = row_dict.get('debit_amount') or 0
            credit = row_dict.get('credit_amount') or 0
            
            transactions.append({
                'id': row_dict.get('id'),
                'journal_entry_id': row_dict.get('journal_entry_id'),
                'account_id': row_dict.get('account_id'),
                'account_code': row_dict.get('account_code', ''),
                'account_name': row_dict.get('account_name', ''),
                'transaction_date': row_dict.get('transaction_date', ''),
                'journal_description': row_dict.get('journal_description') or '',
                'description': row_dict.get('journal_description') or '',
                'debit_amount': debit / 100.0,
                'credit_amount': credit / 100.0,
                'source_type': row_dict.get('source_type') or '',
                'source_id': row_dict.get('source_id') or ''
            })

        conn.close()

        return jsonify({
            'status': 'success',
            'transactions': transactions,
            'total': total,
            'page': page,
            'per_page': per_page,
            'balance': balance,
            'account': {
                'id': account['id'],
                'code': account['code'],
                'name': account['name'],
                'type': account['type']
            }
        })
    except Exception as e:
        app.logger.error(f"Account transactions error: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500
 

@app.route('/api/records/<int:record_id>/mark-discogs-sold', methods=['POST'])
@login_required
@role_required(['admin'])
def mark_discogs_sold(record_id):
    """
    Mark a record as sold on Discogs.
    """
    app.logger.info("=" * 60)
    app.logger.info(f"📝 [DISOOGS_SOLD] Starting mark_discogs_sold for record_id: {record_id}")
    
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        app.logger.info(f"📡 [DISOOGS_SOLD] Fetching record #{record_id} from database")
        cursor.execute('SELECT id, artist, title, notes, store_price, status_id FROM records WHERE id = ?', (record_id,))
        record = cursor.fetchone()
        
        if not record:
            app.logger.error(f"❌ [DISOOGS_SOLD] Record #{record_id} not found in database")
            conn.close()
            return jsonify({
                'status': 'error',
                'error': f'Record #{record_id} not found'
            }), 404
        
        app.logger.info(f"✅ [DISOOGS_SOLD] Record found: {record['artist']} - {record['title']}")
        app.logger.info(f"📊 [DISOOGS_SOLD] Current status: {record['status_id']}, Store price: ${record['store_price']}")
        app.logger.info(f"📝 [DISOOGS_SOLD] Notes: {record['notes']}")
        
        if record['status_id'] in [3, 4]:
            app.logger.warning(f"⚠️ [DISOOGS_SOLD] Record #{record_id} is already marked as sold (status_id: {record['status_id']})")
            conn.close()
            return jsonify({
                'status': 'error',
                'error': f'Record #{record_id} is already marked as sold (status_id: {record["status_id"]})'
            }), 400
        
        app.logger.info(f"🔍 [DISOOGS_SOLD] Looking for PIGSTYLE ID in notes...")
        pigstyle_id = None
        if record['notes']:
            match = re.search(r'\[PIGSTYLE ID:\s*(\d+)\]', record['notes'], re.IGNORECASE)
            if match:
                pigstyle_id = int(match.group(1))
                app.logger.info(f"✅ [DISOOGS_SOLD] Found PIGSTYLE ID {pigstyle_id} in record notes")
            else:
                app.logger.warning(f"⚠️ [DISOOGS_SOLD] No PIGSTYLE ID pattern found in notes")
        
        if not pigstyle_id:
            pigstyle_id = record_id
            app.logger.info(f"🔄 [DISOOGS_SOLD] No PIGSTYLE ID in notes, using record ID as fallback: {pigstyle_id}")
        
        app.logger.info(f"🎯 [DISOOGS_SOLD] Final PIGSTYLE ID: {pigstyle_id}")
        
        token = os.environ.get('DISCOGS_USER_TOKEN')
        if not token:
            app.logger.error(f"❌ [DISOOGS_SOLD] DISCOGS_USER_TOKEN not configured in environment")
            conn.close()
            return jsonify({
                'status': 'error',
                'error': 'DISCOGS_USER_TOKEN not configured in environment'
            }), 500
        
        app.logger.info(f"🔑 [DISOOGS_SOLD] Discogs token found: {token[:10]}...")
        
        app.logger.info(f"📡 [DISOOGS_SOLD] Initializing DiscogsHandler")
        handler = DiscogsHandler(token)
        
        app.logger.info(f"🔍 [DISOOGS_SOLD] Searching for PIGSTYLE ID {pigstyle_id} in Discogs orders...")
        orders_result = handler.get_all_orders()
        
        if not orders_result:
            app.logger.error(f"❌ [DISOOGS_SOLD] Could not fetch Discogs orders. Check Discogs token.")
            conn.close()
            return jsonify({
                'status': 'error',
                'error': f'Could not fetch Discogs orders. Please check your Discogs token.'
            }), 500
        
        app.logger.info(f"✅ [DISOOGS_SOLD] Fetched {len(orders_result)} orders from Discogs")
        
        app.logger.info(f"🔍 [DISOOGS_SOLD] Searching {len(orders_result)} orders for PIGSTYLE ID {pigstyle_id}")
        sale_price = None
        found_order_id = None
        found_item = None
        
        order_count = 0
        for order in orders_result:
            order_count += 1
            if 'items' not in order:
                continue
            
            order_id = order.get('order_id', 'unknown')
            app.logger.debug(f"   📦 [DISOOGS_SOLD] Checking order {order_count}: {order_id} ({len(order.get('items', []))} items)")
                
            for item in order.get('items', []):
                if 'condition_comments' in item:
                    match = re.search(r'\[PIGSTYLE ID:\s*(\d+)\]', item['condition_comments'], re.IGNORECASE)
                    if match and int(match.group(1)) == pigstyle_id:
                        sale_price = item.get('price', 0)
                        found_order_id = order_id
                        found_item = item
                        app.logger.info(f"✅ [DISOOGS_SOLD] Found PIGSTYLE ID {pigstyle_id} in order {found_order_id}")
                        app.logger.info(f"💰 [DISOOGS_SOLD] Sale price: ${sale_price}")
                        break
                
                if 'private_comments' in item:
                    match = re.search(r'\[PIGSTYLE ID:\s*(\d+)\]', item['private_comments'], re.IGNORECASE)
                    if match and int(match.group(1)) == pigstyle_id:
                        sale_price = item.get('price', 0)
                        found_order_id = order_id
                        found_item = item
                        app.logger.info(f"✅ [DISOOGS_SOLD] Found PIGSTYLE ID {pigstyle_id} in private_comments of order {found_order_id}")
                        app.logger.info(f"💰 [DISOOGS_SOLD] Sale price: ${sale_price}")
                        break
                
                if 'release' in item and 'description' in item['release']:
                    match = re.search(r'\[PIGSTYLE ID:\s*(\d+)\]', item['release']['description'], re.IGNORECASE)
                    if match and int(match.group(1)) == pigstyle_id:
                        sale_price = item.get('price', 0)
                        found_order_id = order_id
                        found_item = item
                        app.logger.info(f"✅ [DISOOGS_SOLD] Found PIGSTYLE ID {pigstyle_id} in release description of order {found_order_id}")
                        app.logger.info(f"💰 [DISOOGS_SOLD] Sale price: ${sale_price}")
                        break
            
            if sale_price is not None:
                break
        
        if sale_price is None:
            app.logger.error(f"❌ [DISOOGS_SOLD] Could not find PIGSTYLE ID {pigstyle_id} in any Discogs order")
            app.logger.info(f"📋 [DISOOGS_SOLD] Searched through {order_count} orders")
            conn.close()
            return jsonify({
                'status': 'error',
                'error': f'Could not find Discogs order containing PIGSTYLE ID {pigstyle_id}. '
                         f'Make sure the record has been sold on Discogs and the PIGSTYLE ID is correct.'
            }), 404
        
        app.logger.info(f"🔄 [DISOOGS_SOLD] Updating record #{record_id} with sale price ${sale_price}")
        cursor.execute('''
            UPDATE records 
            SET status_id = 4, 
                store_price = ?,
                date_sold = CURRENT_DATE
            WHERE id = ?
        ''', (sale_price, record_id))
        
        conn.commit()
        app.logger.info(f"✅ [DISOOGS_SOLD] Record #{record_id} updated in database")
        
        cursor.execute('''
            SELECT id, artist, title, store_price, date_sold, status_id
            FROM records 
            WHERE id = ?
        ''', (record_id,))
        
        updated_record = cursor.fetchone()
        conn.close()
        
        app.logger.info(f"✅ [DISOOGS_SOLD] Record #{record_id} marked as sold on Discogs for ${sale_price}")
        app.logger.info(f"📋 [DISOOGS_SOLD] Order ID: {found_order_id}")
        app.logger.info("=" * 60)
        
        return jsonify({
            'status': 'success',
            'message': f'Record marked as sold on Discogs for ${sale_price:.2f}',
            'record': {
                'id': updated_record['id'],
                'artist': updated_record['artist'],
                'title': updated_record['title'],
                'store_price': float(updated_record['store_price']),
                'date_sold': updated_record['date_sold'],
                'status_id': updated_record['status_id']
            },
            'discogs_order_id': found_order_id,
            'pigstyle_id': pigstyle_id
        })
        
    except Exception as e:
        app.logger.error(f"❌ [DISOOGS_SOLD] Error marking record as sold: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500

# ==================== ACCOUNTING: CREATE/UPDATE ACCOUNT ====================

@app.route('/api/accounting/accounts', methods=['POST'])
@login_required
@role_required(['admin'])
def accounting_create_account():
    """Create a new account"""
    try:
        data = request.json
        code = data.get('code')
        name = data.get('name')
        account_type = data.get('type')
        description = data.get('description')
        
        if not code or not name or not account_type:
            return jsonify({'status': 'error', 'error': 'code, name, and type required'}), 400
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT id FROM accounts WHERE code = ?', (code,))
        if cursor.fetchone():
            conn.close()
            return jsonify({'status': 'error', 'error': f'Account code {code} already exists'}), 400
        
        cursor.execute('''
            INSERT INTO accounts (code, name, type, description)
            VALUES (?, ?, ?, ?)
        ''', (code, name, account_type, description))
        
        account_id = cursor.lastrowid
        conn.commit()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'message': 'Account created successfully',
            'account_id': account_id
        })
    except Exception as e:
        app.logger.error(f"Error creating account: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/accounting/accounts/<int:account_id>', methods=['PUT'])
@login_required
@role_required(['admin'])
def accounting_update_account(account_id):
    """Update an existing account"""
    try:
        data = request.json
        code = data.get('code')
        name = data.get('name')
        account_type = data.get('type')
        description = data.get('description')
        
        if not code or not name or not account_type:
            return jsonify({'status': 'error', 'error': 'code, name, and type required'}), 400
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT id FROM accounts WHERE id = ?', (account_id,))
        if not cursor.fetchone():
            conn.close()
            return jsonify({'status': 'error', 'error': 'Account not found'}), 404
        
        cursor.execute('SELECT id FROM accounts WHERE code = ? AND id != ?', (code, account_id))
        if cursor.fetchone():
            conn.close()
            return jsonify({'status': 'error', 'error': f'Account code {code} already exists'}), 400
        
        cursor.execute('''
            UPDATE accounts SET code = ?, name = ?, type = ?, description = ?
            WHERE id = ?
        ''', (code, name, account_type, description, account_id))
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'message': 'Account updated successfully'
        })
    except Exception as e:
        app.logger.error(f"Error updating account: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/accounting/accounts/<int:account_id>', methods=['DELETE'])
@login_required
@role_required(['admin'])
def accounting_delete_account(account_id):
    """Delete an account and unpost all its transactions"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT id, code, name FROM accounts WHERE id = ?', (account_id,))
        account = cursor.fetchone()
        if not account:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Account not found'}), 404
        
        cursor.execute('''
            SELECT DISTINCT je.id as entry_id, je.source_type, je.source_id
            FROM journal_lines jl
            JOIN journal_entries je ON jl.journal_entry_id = je.id
            WHERE jl.account_id = ?
        ''', (account_id,))
        entries = cursor.fetchall()
        
        unposted_count = 0
        
        for entry in entries:
            source_type = entry['source_type']
            source_id = entry['source_id']
            
            if source_type in ['plaid', 'historic']:
                if source_type == 'historic':
                    cursor.execute('UPDATE bank_transactions SET processed = 0 WHERE id = ?', (int(source_id),))
                unposted_count += 1
            
            cursor.execute('DELETE FROM journal_lines WHERE journal_entry_id = ?', (entry['entry_id'],))
            cursor.execute('DELETE FROM journal_entries WHERE id = ?', (entry['entry_id'],))
        
        cursor.execute('DELETE FROM accounts WHERE id = ?', (account_id,))
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'message': f'Account {account["code"]} - {account["name"]} deleted successfully',
            'unposted_count': unposted_count
        })
    except Exception as e:
        app.logger.error(f"Error deleting account: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/accounting/cogs-calculation', methods=['GET'])
@login_required
@role_required(['admin'])
def cogs_calculation():
    """
    Returns the detailed COGS calculation for a given month.
    """
    month = request.args.get('month')
    if not month:
        return jsonify({'status': 'error', 'error': 'month required'}), 400

    try:
        from datetime import datetime, timedelta
        year, month_num = month.split('-')
        start_date = datetime(int(year), int(month_num), 1)
        if int(month_num) == 12:
            end_date = datetime(int(year) + 1, 1, 1) - timedelta(days=1)
        else:
            end_date = datetime(int(year), int(month_num) + 1, 1) - timedelta(days=1)
        
        start_str = start_date.strftime('%Y-%m-%d')
        end_str = end_date.strftime('%Y-%m-%d')
        
        conn = get_db()
        cursor = conn.cursor()
        
        try:
            new_rate, used_rate = get_cogs_rates()
        except ValueError as e:
            return jsonify({'status': 'error', 'error': str(e)}), 400
        
        cursor.execute('''
            SELECT 
                r.id,
                r.artist,
                r.title,
                r.store_price as sale_price,
                r.batch_id,
                r.condition_sleeve_id,
                r.condition_disc_id,
                r.date_sold
            FROM records r
            WHERE r.status_id = 3
              AND r.date_sold >= ? AND r.date_sold <= ?
            ORDER BY r.date_sold
        ''', (start_str, end_str))
        records = cursor.fetchall()
        
        records_list = []
        total_cogs = 0
        batch_ids = set()
        
        for rec in records:
            rec_dict = dict(rec)
            
            if rec_dict['batch_id']:
                batch_ids.add(rec_dict['batch_id'])
                cogs_value = None
            else:
                if rec_dict['condition_sleeve_id'] == 1 and rec_dict['condition_disc_id'] == 1:
                    cogs_value = rec_dict['sale_price'] * new_rate
                else:
                    cogs_value = rec_dict['sale_price'] * used_rate
            
            rec_dict['cogs'] = cogs_value
            
            records_list.append({
                'id': rec_dict['id'],
                'artist': rec_dict['artist'] or '',
                'title': rec_dict['title'] or '',
                'sale_price': float(rec_dict['sale_price'] or 0),
                'cogs': float(rec_dict['cogs']) if rec_dict['cogs'] is not None else None,
                'batch_id': rec_dict['batch_id'],
                'date_sold': rec_dict['date_sold']
            })
        
        batch_allocations = []
        for batch_id in batch_ids:
            cursor.execute('''
                SELECT total_purchase_price as total_cost
                FROM purchases
                WHERE id = ?
            ''', (batch_id,))
            batch_row = cursor.fetchone()
            
            if not batch_row or batch_row['total_cost'] is None:
                cursor.execute('''
                    SELECT jl.debit_amount / 100.0 as total_cost
                    FROM journal_lines jl
                    JOIN journal_entries je ON jl.journal_entry_id = je.id
                    WHERE je.source_type = 'purchase' AND je.source_id = ?
                      AND jl.account_id = (SELECT id FROM accounts WHERE code = '1050')
                ''', (str(batch_id),))
                batch_row = cursor.fetchone()
            
            if batch_row and batch_row['total_cost']:
                total_cost = float(batch_row['total_cost'])
                
                cursor.execute('''
                    SELECT SUM(store_price) as total_store_price
                    FROM records
                    WHERE batch_id = ?
                ''', (batch_id,))
                price_row = cursor.fetchone()
                
                if price_row and price_row['total_store_price'] and price_row['total_store_price'] > 0:
                    total_store_price = float(price_row['total_store_price'])
                    
                    cursor.execute('''
                        SELECT r.id, r.store_price
                        FROM records r
                        WHERE r.batch_id = ? AND r.status_id = 3 
                          AND r.date_sold >= ? AND r.date_sold <= ?
                    ''', (batch_id, start_str, end_str))
                    sold_records = cursor.fetchall()
                    
                    for sold_rec in sold_records:
                        sold_price = float(sold_rec['store_price'])
                        allocated_cogs = (sold_price / total_store_price) * total_cost
                        
                        for rec in records_list:
                            if rec['id'] == sold_rec['id']:
                                rec['cogs'] = allocated_cogs
                                break
                    
                    cursor.execute('''
                        SELECT SUM(store_price) as sold_store_price
                        FROM records
                        WHERE batch_id = ? AND status_id = 3 
                          AND date_sold >= ? AND date_sold <= ?
                    ''', (batch_id, start_str, end_str))
                    sold_row = cursor.fetchone()
                    sold_store_price = float(sold_row['sold_store_price']) if sold_row and sold_row['sold_store_price'] else 0
                    
                    allocated_total = (sold_store_price / total_store_price) * total_cost if total_store_price > 0 else 0
                    
                    batch_allocations.append({
                        'batch_id': batch_id,
                        'total_cost': total_cost,
                        'sold_store_price': sold_store_price,
                        'total_store_price': total_store_price,
                        'allocated': allocated_total,
                        'source': 'purchases.total_purchase_price' if batch_row.get('total_cost') is not None else 'journal_lines'
                    })
        
        total_cogs = sum(r['cogs'] for r in records_list if r['cogs'] is not None)
        
        conn.close()
        
        return jsonify({
            'status': 'success',
            'month': month,
            'total_cogs': total_cogs,
            'records': records_list,
            'batch_allocations': batch_allocations
        })
        
    except Exception as e:
        app.logger.error(f"COGS calculation error: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500


# ==================== ACCOUNTING: BALANCE SHEET ====================

@app.route('/api/accounting/balance-sheet', methods=['GET'])
@login_required
@role_required(['admin'])
def balance_sheet():
    """
    Returns balance sheet data - cumulative balances for asset, liability, and equity accounts over time.
    """
    start = request.args.get('start')
    end = request.args.get('end')
    if not start or not end:
        return jsonify({'status': 'error', 'error': 'start and end required'}), 400

    try:
        from datetime import datetime, timedelta
        
        start_date = datetime.strptime(start, '%Y-%m-%d')
        end_date = datetime.strptime(end, '%Y-%m-%d')
        
        months = []
        current = start_date
        while current <= end_date:
            months.append(current.strftime('%Y-%m'))
            if current.month == 12:
                current = current.replace(year=current.year+1, month=1, day=1)
            else:
                current = current.replace(month=current.month+1, day=1)
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT id, code, name, type 
            FROM accounts 
            WHERE type IN ('asset', 'liability', 'equity')
            ORDER BY type, code
        ''')
        accounts = cursor.fetchall()
        
        account_breakdown = {}
        
        for account in accounts:
            account_id = account['id']
            account_name = account['name']
            account_type = account['type']
            
            running_balance = 0
            
            for month in months:
                month_date = datetime.strptime(month + '-01', '%Y-%m-%d')
                if month_date.month == 12:
                    last_day = month_date.replace(year=month_date.year+1, month=1, day=1) - timedelta(days=1)
                else:
                    last_day = month_date.replace(month=month_date.month+1, day=1) - timedelta(days=1)
                last_day_str = last_day.strftime('%Y-%m-%d')
                
                cursor.execute('''
                    SELECT 
                        COALESCE(SUM(jl.debit_amount - jl.credit_amount), 0) as balance
                    FROM journal_lines jl
                    JOIN journal_entries je ON jl.journal_entry_id = je.id
                    WHERE jl.account_id = ?
                      AND je.transaction_date <= ?
                ''', (account_id, last_day_str))
                
                row = cursor.fetchone()
                balance = row['balance'] / 100.0 if row and row['balance'] else 0
                
                if account_type == 'liability':
                    balance = -balance
                
                running_balance = balance
                
                if abs(balance) > 0.01 or month == months[0]:
                    if month not in account_breakdown:
                        account_breakdown[month] = {}
                    account_breakdown[month][account_name] = balance
        
        conn.close()
        
        for month in months:
            if month not in account_breakdown:
                account_breakdown[month] = {}
        
        for month in months:
            if month in account_breakdown:
                month_data = account_breakdown[month]
                
                total_assets = 0
                total_liabilities = 0
                total_equity = 0
                net_assets = 0
                
                conn2 = get_db()
                cur2 = conn2.cursor()
                cur2.execute('SELECT id, code, name, type FROM accounts WHERE type IN ("asset", "liability", "equity")')
                all_accounts = cur2.fetchall()
                conn2.close()
                
                account_type_map = {}
                for acc in all_accounts:
                    account_type_map[acc['name']] = acc['type']
                
                for account_name, balance in month_data.items():
                    acc_type = account_type_map.get(account_name, 'unknown')
                    if acc_type == 'asset':
                        total_assets += balance
                    elif acc_type == 'liability':
                        total_liabilities += balance
                    elif acc_type == 'equity':
                        total_equity += balance
                
                net_assets = total_assets + total_liabilities + total_equity
                
                if abs(total_assets) > 0.01:
                    month_data['Total Assets'] = total_assets
                if abs(total_liabilities) > 0.01:
                    month_data['Total Liabilities'] = total_liabilities
                if abs(total_equity) > 0.01:
                    month_data['Total Equity'] = total_equity
                if abs(net_assets) > 0.01:
                    month_data['Net Assets (A - L + E)'] = net_assets
        
        return jsonify({
            'status': 'success',
            'months': months,
            'account_breakdown': account_breakdown
        })
        
    except Exception as e:
        app.logger.error(f"Balance sheet error: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500

# ============================================================
# DEBTOR / CREDITOR SYSTEM ENDPOINTS
# ============================================================
# ============================================================
# GENERIC SQUARE PAYMENT LINK ENDPOINTS
# ============================================================

@app.route('/api/square/create-payment-link', methods=['POST'])
def create_square_payment_link():
    """Create a generic Square payment link."""
    try:
        data = request.json
        
        amount = float(data.get('amount', 0))
        if amount <= 0:
            return jsonify({'status': 'error', 'error': 'Invalid amount'}), 400
        
        purpose = data.get('purpose')
        if not purpose:
            return jsonify({'status': 'error', 'error': 'purpose required'}), 400
        
        metadata = data.get('metadata', {})
        metadata['purpose'] = purpose
        
        item_name = data.get('item_name', f"Payment - {purpose}")
        
        redirect_url = data.get('redirect_url')
        if not redirect_url:
            redirect_path = data.get('redirect_path', '/gift-cards')
            redirect_url = request.host_url.rstrip('/') + redirect_path
        
        print(f"🔀 Redirect URL: {redirect_url}")
        
        access_token = os.environ.get('SQUARE_ACCESS_TOKEN')
        location_id = os.environ.get('SQUARE_LOCATION_ID')
        
        if not access_token or not location_id:
            return jsonify({'status': 'error', 'error': 'Square not configured'}), 500
        
        headers = {
            'Authorization': f'Bearer {access_token}',
            'Content-Type': 'application/json',
            'Square-Version': '2026-01-22'
        }
        
        payload = {
            "idempotency_key": str(uuid.uuid4()),
            "order": {
                "location_id": location_id,
                "line_items": [{
                    "name": item_name,
                    "quantity": "1",
                    "base_price_money": {
                        "amount": int(round(amount * 100)),
                        "currency": "USD"
                    }
                }],
                "metadata": metadata
            },
            "checkout_options": {
                "redirect_url": redirect_url
            }
        }
        
        response = requests.post(
            'https://connect.squareup.com/v2/online-checkout/payment-links',
            headers=headers,
            json=payload,
            timeout=30
        )
        
        if response.status_code != 200:
            app.logger.error(f"Square payment link error: {response.text}")
            return jsonify({'status': 'error', 'error': 'Failed to create payment link'}), 400
        
        result = response.json()
        payment_link = result.get('payment_link', {})
        
        return jsonify({
            'status': 'success',
            'checkout_url': payment_link.get('url'),
            'payment_link_id': payment_link.get('id'),
            'metadata': metadata
        })
        
    except Exception as e:
        app.logger.error(f"Create payment link error: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

 


def handle_donation_payment(payment_id, amount, metadata):
    """Handle a donation payment."""
    try:
        campaign = metadata.get('campaign', 'general')
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT id FROM accounts WHERE code = ?', ('2015',))
        payable = cursor.fetchone()
        cursor.execute('SELECT id FROM accounts WHERE code = ?', ('1015',))
        cash = cursor.fetchone()
        
        if not payable or not cash:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Required accounts not found'}), 500
        
        amount_cents = int(round(amount * 100))
        today = datetime.now().strftime('%Y-%m-%d')
        
        cursor.execute('''
            INSERT INTO journal_entries (transaction_date, description, source_type, source_id)
            VALUES (?, ?, ?, ?)
        ''', (today, f"BERNIE | ISSUE | Donation - ${amount:.2f} ({campaign})", 'bernie_donation', payment_id))
        entry_id = cursor.lastrowid
        
        cursor.execute('''
            INSERT INTO journal_lines (journal_entry_id, account_id, debit_amount, credit_amount)
            VALUES (?, ?, ?, ?)
        ''', (entry_id, cash['id'], amount_cents, 0))
        
        cursor.execute('''
            INSERT INTO journal_lines (journal_entry_id, account_id, debit_amount, credit_amount)
            VALUES (?, ?, ?, ?)
        ''', (entry_id, payable['id'], 0, amount_cents))
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'purpose': 'donation',
            'campaign': campaign,
            'amount': amount,
            'entry_id': entry_id
        })
        
    except Exception as e:
        app.logger.error(f"Handle donation payment error: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


def handle_store_credit_payment(payment_id, amount, metadata):
    """Handle a store credit purchase."""
    try:
        debtor_name = metadata.get('debtor_name', '').upper()
        if not debtor_name:
            return jsonify({'status': 'error', 'error': 'debtor_name required for store credit'}), 400
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT id FROM accounts WHERE code = ?', ('2015',))
        payable = cursor.fetchone()
        cursor.execute('SELECT id FROM accounts WHERE code = ?', ('1015',))
        cash = cursor.fetchone()
        
        if not payable or not cash:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Required accounts not found'}), 500
        
        credit_value = amount * 1.5
        amount_cents = int(round(credit_value * 100))
        today = datetime.now().strftime('%Y-%m-%d')
        
        cursor.execute('''
            INSERT INTO journal_entries (transaction_date, description, source_type, source_id)
            VALUES (?, ?, ?, ?)
        ''', (today, f"{debtor_name} | ISSUE | Store credit - ${credit_value:.2f} (cash paid ${amount:.2f})", 'store_credit', payment_id))
        entry_id = cursor.lastrowid
        
        cursor.execute('''
            INSERT INTO journal_lines (journal_entry_id, account_id, debit_amount, credit_amount)
            VALUES (?, ?, ?, ?)
        ''', (entry_id, payable['id'], amount_cents, 0))
        
        cursor.execute('SELECT id FROM accounts WHERE code = ?', ('4050',))
        credit_account = cursor.fetchone()
        if not credit_account:
            cursor.execute('SELECT id FROM accounts WHERE code = ?', ('4000',))
            credit_account = cursor.fetchone()
        
        if credit_account:
            cursor.execute('''
                INSERT INTO journal_lines (journal_entry_id, account_id, debit_amount, credit_amount)
                VALUES (?, ?, ?, ?)
            ''', (entry_id, credit_account['id'], 0, amount_cents))
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'purpose': 'store_credit',
            'debtor_name': debtor_name,
            'credit_value': credit_value,
            'cash_paid': amount,
            'entry_id': entry_id
        })
        
    except Exception as e:
        app.logger.error(f"Handle store credit payment error: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


# ============================================================
# DEBTOR / CREDITOR SYSTEM ENDPOINTS
# ============================================================

@app.route('/api/debtor/lookup', methods=['POST'])
@login_required
@role_required(['admin'])
def debtor_lookup():
    """Look up a debtor by name and get their balance and transaction history."""
    try:
        data = request.json
        debtor_name = data.get('name', '').strip().upper()
        
        if not debtor_name:
            return jsonify({'status': 'error', 'error': 'Name required'}), 400
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT description, source_type FROM journal_entries
            WHERE description LIKE ?
            LIMIT 1
        ''', (f'{debtor_name} | %',))
        
        row = cursor.fetchone()
        original_name = debtor_name
        
        if not row and not debtor_name.startswith('GIFT-'):
            cursor.execute('''
                SELECT description, source_type FROM journal_entries
                WHERE description LIKE ?
                LIMIT 1
            ''', (f'% | {debtor_name} | %',))
            row = cursor.fetchone()
            
            if row:
                parts = row['description'].split(' | ')
                if parts and parts[0].strip():
                    debtor_name = parts[0].strip()
        
        if not row:
            conn.close()
            return jsonify({'status': 'error', 'error': f'Debtor not found: {original_name}'}), 404
        
        cursor.execute('''
            SELECT 
                COALESCE(SUM(jl.debit_amount - jl.credit_amount), 0) / 100.0 as balance
            FROM journal_entries je
            JOIN journal_lines jl ON jl.journal_entry_id = je.id
            JOIN accounts a ON a.id = jl.account_id
            WHERE je.description LIKE ?
              AND a.code = '2015'
        ''', (f'{debtor_name} | %',))
        
        balance_row = cursor.fetchone()
        raw_balance = balance_row['balance'] if balance_row else 0
        
        balance = abs(raw_balance)
        
        if balance == 0:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Debtor not found (balance is $0)'}), 404
        
        cursor.execute('''
            SELECT 
                je.id as journal_entry_id,
                je.transaction_date,
                je.description,
                je.source_type,
                COALESCE(SUM(jl.debit_amount - jl.credit_amount), 0) / 100.0 as raw_amount
            FROM journal_entries je
            JOIN journal_lines jl ON jl.journal_entry_id = je.id
            JOIN accounts a ON a.id = jl.account_id
            WHERE je.description LIKE ?
              AND a.code = '2015'
            GROUP BY je.id
            ORDER BY je.transaction_date DESC, je.id DESC
        ''', (f'{debtor_name} | %',))
        
        rows = cursor.fetchall()
        conn.close()
        
        entries = []
        for row in rows:
            amount = abs(row['raw_amount']) if row['raw_amount'] else 0
            entries.append({
                'journal_entry_id': row['journal_entry_id'],
                'transaction_date': row['transaction_date'],
                'description': row['description'],
                'amount': amount,
                'source_type': row['source_type']
            })
        
        is_gift_card = debtor_name.startswith('GIFT-')
        is_bernie = debtor_name == 'BERNIE'
        can_cash_out = not is_gift_card and not is_bernie
        
        return jsonify({
            'status': 'success',
            'debtor': debtor_name,
            'balance': balance,
            'is_gift_card': is_gift_card,
            'is_bernie': is_bernie,
            'can_cash_out': can_cash_out,
            'entries': entries
        })
        
    except Exception as e:
        app.logger.error(f"Debtor lookup error: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/debtor/list', methods=['GET'])
@login_required
@role_required(['admin'])
def debtor_list():
    """Get a list of all unique debtors with their display names."""
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT DISTINCT 
                SUBSTR(description, 1, INSTR(description, ' | ') - 1) as debtor_name,
                description,
                source_type
            FROM journal_entries
            WHERE description LIKE '% | %'
            ORDER BY debtor_name
        ''')
        
        debtors_raw = cursor.fetchall()
        conn.close()
        
        result = []
        seen_names = set()
        
        for row in debtors_raw:
            name = row['debtor_name']
            if not name:
                continue
            
            if name in seen_names:
                continue
            seen_names.add(name)
            
            conn2 = get_db()
            cur2 = conn2.cursor()
            cur2.execute('''
                SELECT 
                    COALESCE(SUM(jl.debit_amount - jl.credit_amount), 0) / 100.0 as balance
                FROM journal_entries je
                JOIN journal_lines jl ON jl.journal_entry_id = je.id
                JOIN accounts a ON a.id = jl.account_id
                WHERE je.description LIKE ?
                  AND a.code = '2015'
            ''', (f'{name} | %',))
            bal = cur2.fetchone()
            conn2.close()
            
            balance = abs(bal['balance']) if bal else 0
            
            if balance <= 0:
                continue
            
            display_name = name
            
            if name.startswith('GIFT-'):
                parts = row['description'].split(' | ')
                if len(parts) >= 2 and parts[1].strip():
                    recipient = parts[1].strip()
                    display_name = f"{recipient} - {name}"
                else:
                    display_name = f"Bearer - {name}"
            
            result.append({
                'name': name,
                'display_name': display_name,
                'balance': balance
            })
        
        result.sort(key=lambda x: x['balance'], reverse=True)
        
        return jsonify({
            'status': 'success',
            'debtors': result
        })
        
    except Exception as e:
        app.logger.error(f"Debtor list error: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/debtor/redeem', methods=['POST'])
@login_required
@role_required(['admin'])
def debtor_redeem():
    """Redeem debtor credit for a purchase."""
    try:
        data = request.json
        debtor_name = data.get('name', '').strip().upper()
        amount = float(data.get('amount', 0))
        description = data.get('description', '').strip()
        
        if not debtor_name:
            return jsonify({'status': 'error', 'error': 'Debtor name required'}), 400
        if amount <= 0:
            return jsonify({'status': 'error', 'error': 'Amount must be greater than 0'}), 400
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT 
                COALESCE(SUM(jl.debit_amount - jl.credit_amount), 0) / 100.0 as balance
            FROM journal_entries je
            JOIN journal_lines jl ON jl.journal_entry_id = je.id
            JOIN accounts a ON a.id = jl.account_id
            WHERE je.description LIKE ?
              AND a.code = '2015'
        ''', (f'{debtor_name} | %',))
        
        result = cursor.fetchone()
        raw_balance = result['balance'] if result else 0
        
        balance = abs(raw_balance)
        
        if balance < amount:
            conn.close()
            return jsonify({'status': 'error', 'error': f'Insufficient balance. Available: ${balance:.2f}'}), 400
        
        cursor.execute('SELECT id FROM accounts WHERE code = ?', ('2015',))
        payable = cursor.fetchone()
        cursor.execute('SELECT id FROM accounts WHERE code = ?', ('4000',))
        revenue = cursor.fetchone()
        
        if not payable or not revenue:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Required accounts not found'}), 500
        
        today = datetime.now().strftime('%Y-%m-%d')
        amount_cents = int(round(amount * 100))
        
        cursor.execute('''
            INSERT INTO journal_entries (transaction_date, description, source_type, source_id)
            VALUES (?, ?, ?, ?)
        ''', (today, f"{debtor_name} | REDEEM | {description}", 'debtor_redeem', debtor_name))
        entry_id = cursor.lastrowid
        
        cursor.execute('''
            INSERT INTO journal_lines (journal_entry_id, account_id, debit_amount, credit_amount)
            VALUES (?, ?, ?, ?)
        ''', (entry_id, payable['id'], amount_cents, 0))
        
        cursor.execute('''
            INSERT INTO journal_lines (journal_entry_id, account_id, debit_amount, credit_amount)
            VALUES (?, ?, ?, ?)
        ''', (entry_id, revenue['id'], 0, amount_cents))
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'message': f'${amount:.2f} redeemed from {debtor_name}',
            'entry_id': entry_id,
            'new_balance': balance - amount
        })
        
    except Exception as e:
        app.logger.error(f"Debtor redeem error: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/debtor/issue', methods=['POST'])
@login_required
@role_required(['admin'])
def debtor_issue():
    """Issue store credit to a debtor."""
    try:
        data = request.json
        debtor_name = data.get('name', '').strip().upper()
        cash_value = float(data.get('cash_value', 0))
        reason = data.get('reason', '').strip()
        
        if not debtor_name:
            return jsonify({'status': 'error', 'error': 'Debtor name required'}), 400
        if cash_value <= 0:
            return jsonify({'status': 'error', 'error': 'Cash value must be greater than 0'}), 400
        if not reason:
            return jsonify({'status': 'error', 'error': 'Reason required'}), 400
        
        credit_value = cash_value * 1.5
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT id FROM accounts WHERE code = ?', ('2015',))
        payable = cursor.fetchone()
        if not payable:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Payable account not found'}), 500
        
        cursor.execute('SELECT id FROM accounts WHERE code = ?', ('4050',))
        credit_account = cursor.fetchone()
        if not credit_account:
            cursor.execute('SELECT id FROM accounts WHERE code = ?', ('4000',))
            credit_account = cursor.fetchone()
        
        if not credit_account:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Revenue account not found'}), 500
        
        today = datetime.now().strftime('%Y-%m-%d')
        amount_cents = int(round(credit_value * 100))
        
        cursor.execute('''
            INSERT INTO journal_entries (transaction_date, description, source_type, source_id)
            VALUES (?, ?, ?, ?)
        ''', (today, f"{debtor_name} | ISSUE | {reason} (cash value ${cash_value:.2f})", 'store_credit', debtor_name))
        entry_id = cursor.lastrowid
        
        cursor.execute('''
            INSERT INTO journal_lines (journal_entry_id, account_id, debit_amount, credit_amount)
            VALUES (?, ?, ?, ?)
        ''', (entry_id, payable['id'], amount_cents, 0))
        
        cursor.execute('''
            INSERT INTO journal_lines (journal_entry_id, account_id, debit_amount, credit_amount)
            VALUES (?, ?, ?, ?)
        ''', (entry_id, credit_account['id'], 0, amount_cents))
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'message': f'Store credit issued: ${credit_value:.2f} to {debtor_name}',
            'entry_id': entry_id,
            'credit_value': credit_value,
            'cash_value': cash_value,
            'debtor': debtor_name
        })
        
    except Exception as e:
        app.logger.error(f"Debtor issue error: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/debtor/cashout', methods=['POST'])
@login_required
@role_required(['admin'])
def debtor_cashout():
    """Cash out debtor store credit at 2/3 value."""
    try:
        data = request.json
        debtor_name = data.get('name', '').strip().upper()
        
        if not debtor_name:
            return jsonify({'status': 'error', 'error': 'Debtor name required'}), 400
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT 
                COALESCE(SUM(jl.debit_amount - jl.credit_amount), 0) / 100.0 as balance
            FROM journal_entries je
            JOIN journal_lines jl ON jl.journal_entry_id = je.id
            JOIN accounts a ON a.id = jl.account_id
            WHERE je.description LIKE ?
              AND a.code = '2015'
        ''', (f'{debtor_name} | %',))
        
        result = cursor.fetchone()
        raw_balance = result['balance'] if result else 0
        balance = abs(raw_balance)
        
        if balance <= 0:
            conn.close()
            return jsonify({'status': 'error', 'error': 'No balance to cash out'}), 400
        
        if debtor_name.startswith('GIFT-'):
            conn.close()
            return jsonify({'status': 'error', 'error': 'Gift cards cannot be exchanged for cash'}), 400
        if debtor_name == 'BERNIE':
            conn.close()
            return jsonify({'status': 'error', 'error': 'Bernie funds must be donated, not cashed out'}), 400
        
        cash_amount = balance * (2/3)
        amount_cents = int(round(cash_amount * 100))
        credit_cents = int(round(balance * 100))
        
        cursor.execute('SELECT id FROM accounts WHERE code = ?', ('2015',))
        payable = cursor.fetchone()
        if not payable:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Payable account not found'}), 500
        
        cursor.execute('SELECT id FROM accounts WHERE code = ?', ('1015',))
        cash = cursor.fetchone()
        if not cash:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Cash account not found'}), 500
        
        cursor.execute('SELECT id FROM accounts WHERE code = ?', ('4051',))
        discount = cursor.fetchone()
        
        today = datetime.now().strftime('%Y-%m-%d')
        
        cursor.execute('''
            INSERT INTO journal_entries (transaction_date, description, source_type, source_id)
            VALUES (?, ?, ?, ?)
        ''', (today, f"{debtor_name} | CASHOUT | Cashed out credit (${balance:.2f} credit = ${cash_amount:.2f} cash)", 'store_credit_cashout', debtor_name))
        entry_id = cursor.lastrowid
        
        cursor.execute('''
            INSERT INTO journal_lines (journal_entry_id, account_id, debit_amount, credit_amount)
            VALUES (?, ?, ?, ?)
        ''', (entry_id, payable['id'], credit_cents, 0))
        
        cursor.execute('''
            INSERT INTO journal_lines (journal_entry_id, account_id, debit_amount, credit_amount)
            VALUES (?, ?, ?, ?)
        ''', (entry_id, cash['id'], 0, amount_cents))
        
        if discount:
            discount_cents = credit_cents - amount_cents
            if discount_cents > 0:
                cursor.execute('''
                    INSERT INTO journal_lines (journal_entry_id, account_id, debit_amount, credit_amount)
                    VALUES (?, ?, ?, ?)
                ''', (entry_id, discount['id'], 0, discount_cents))
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'message': f'Cashed out ${cash_amount:.2f} to {debtor_name}',
            'entry_id': entry_id,
            'credit_cashed_out': balance,
            'cash_paid': cash_amount
        })
        
    except Exception as e:
        app.logger.error(f"Debtor cashout error: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

 
@app.route('/api/bernie/donate', methods=['POST'])
@login_required
@role_required(['admin'])
def bernie_donate():
    """Donate Bernie fund balance to the campaign."""
    try:
        data = request.json
        amount = float(data.get('amount', 0))
        
        if amount <= 0:
            return jsonify({'status': 'error', 'error': 'Amount must be greater than 0'}), 400
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT 
                COALESCE(SUM(
                    CASE 
                        WHEN jl.debit_amount > 0 THEN jl.debit_amount 
                        ELSE -jl.credit_amount 
                    END
                ), 0) / 100.0 as balance
            FROM journal_entries je
            JOIN journal_lines jl ON jl.journal_entry_id = je.id
            WHERE je.description LIKE ?
        ''', ('BERNIE | %',))
        
        result = cursor.fetchone()
        balance = result['balance'] if result else 0
        
        if balance < amount:
            conn.close()
            return jsonify({'status': 'error', 'error': f'Insufficient Bernie balance. Available: ${balance:.2f}'}), 400
        
        cursor.execute('SELECT id FROM accounts WHERE code = ?', ('2015',))
        payable = cursor.fetchone()
        if not payable:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Payable account not found'}), 500
        
        cursor.execute('SELECT id FROM accounts WHERE code = ?', ('1015',))
        cash = cursor.fetchone()
        if not cash:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Cash account not found'}), 500
        
        today = datetime.now().strftime('%Y-%m-%d')
        amount_cents = int(round(amount * 100))
        
        cursor.execute('''
            INSERT INTO journal_entries (transaction_date, description, source_type, source_id)
            VALUES (?, ?, ?, ?)
        ''', (today, f"BERNIE | REDEEM | Donation to Bernie Sanders campaign", 'bernie_donate', 'BERNIE'))
        entry_id = cursor.lastrowid
        
        cursor.execute('''
            INSERT INTO journal_lines (journal_entry_id, account_id, debit_amount, credit_amount)
            VALUES (?, ?, ?, ?)
        ''', (entry_id, payable['id'], amount_cents, 0))
        
        cursor.execute('''
            INSERT INTO journal_lines (journal_entry_id, account_id, debit_amount, credit_amount)
            VALUES (?, ?, ?, ?)
        ''', (entry_id, cash['id'], 0, amount_cents))
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'message': f'${amount:.2f} donated to Bernie Sanders campaign',
            'entry_id': entry_id,
            'new_balance': balance - amount
        })
        
    except Exception as e:
        app.logger.error(f"Bernie donate error: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/accounting/account-balance', methods=['GET'])
@login_required
@role_required(['admin'])
def account_balance():
    """Get the balance of a specific account by code."""
    try:
        account_code = request.args.get('account_code')
        if not account_code:
            return jsonify({'status': 'error', 'error': 'account_code required'}), 400
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT id FROM accounts WHERE code = ?', (account_code,))
        account = cursor.fetchone()
        if not account:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Account not found'}), 404
        
        cursor.execute('''
            SELECT COALESCE(SUM(jl.debit_amount - jl.credit_amount), 0) / 100.0 as balance
            FROM journal_lines jl
            JOIN journal_entries je ON jl.journal_entry_id = je.id
            WHERE jl.account_id = ?
        ''', (account['id'],))
        
        result = cursor.fetchone()
        conn.close()
        
        raw_balance = result['balance'] if result else 0
        
        if account_code == '2015':
            balance = abs(raw_balance)
        else:
            balance = raw_balance
        
        return jsonify({
            'status': 'success',
            'account_code': account_code,
            'balance': balance
        })
        
    except Exception as e:
        app.logger.error(f"Account balance error: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

# ============================================================
# GENERIC SQUARE PAYMENT LINK ENDPOINTS
# ============================================================
@app.route('/api/square/payment-metadata/<payment_id>', methods=['GET'])
@login_required
def get_payment_metadata(payment_id):
    """Get metadata from a Square payment."""
    try:
        headers = {
            'Authorization': f'Bearer {os.environ.get("SQUARE_ACCESS_TOKEN")}',
            'Content-Type': 'application/json',
            'Square-Version': '2026-01-22'
        }
        
        response = requests.get(
            f'https://connect.squareup.com/v2/payments/{payment_id}',
            headers=headers,
            timeout=30
        )
        
        if response.status_code != 200:
            return jsonify({'status': 'error', 'error': 'Payment not found'}), 400
        
        payment = response.json().get('payment', {})
        order_id = payment.get('order_id')
        
        if order_id:
            order_response = requests.get(
                f'https://connect.squareup.com/v2/orders/{order_id}',
                headers=headers,
                timeout=30
            )
            if order_response.status_code == 200:
                order = order_response.json().get('order', {})
                metadata = order.get('metadata', {})
                return jsonify({
                    'status': 'success',
                    'metadata': metadata
                })
        
        return jsonify({
            'status': 'success',
            'metadata': payment.get('metadata', {})
        })
        
    except Exception as e:
        app.logger.error(f"Get payment metadata error: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500
    
@app.route('/api/square/order-payment/<order_id>', methods=['GET'])
@login_required
def get_order_payment(order_id):
    """Get the payment_id from an order."""
    try:
        headers = {
            'Authorization': f'Bearer {os.environ.get("SQUARE_ACCESS_TOKEN")}',
            'Content-Type': 'application/json',
            'Square-Version': '2026-01-22'
        }
        
        response = requests.get(
            f'https://connect.squareup.com/v2/orders/{order_id}',
            headers=headers,
            timeout=30
        )
        
        if response.status_code != 200:
            return jsonify({'status': 'error', 'error': 'Order not found'}), 400
        
        order = response.json().get('order', {})
        payment_id = order.get('metadata', {}).get('payment_id')
        
        if not payment_id:
            tenders = order.get('tenders', [])
            for tender in tenders:
                if tender.get('payment_id'):
                    payment_id = tender.get('payment_id')
                    break
        
        return jsonify({
            'status': 'success',
            'payment_id': payment_id
        })
        
    except Exception as e:
        app.logger.error(f"Get order payment error: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/payment/confirm', methods=['POST'])
def confirm_payment():
    """
    Confirm a Square payment and execute the appropriate action
    based on the purpose stored in metadata.
    """
    try:
        data = request.json
        payment_id = data.get('payment_id')
        metadata = data.get('metadata', {})
        gift_card_id = data.get('gift_card_id')
        
        if not payment_id:
            return jsonify({'status': 'error', 'error': 'payment_id required'}), 400
        
        headers = {
            'Authorization': f'Bearer {os.environ.get("SQUARE_ACCESS_TOKEN")}',
            'Content-Type': 'application/json',
            'Square-Version': '2026-01-22'
        }
        
        response = requests.get(
            f'https://connect.squareup.com/v2/payments/{payment_id}',
            headers=headers,
            timeout=30
        )
        
        if response.status_code != 200:
            return jsonify({'status': 'error', 'error': 'Payment not found'}), 400
        
        payment = response.json().get('payment', {})
        
        if payment.get('status') != 'COMPLETED':
            return jsonify({'status': 'error', 'error': 'Payment not completed'}), 400
        
        amount = payment.get('amount_money', {}).get('amount', 0) / 100
        
        purpose = metadata.get('purpose')
        if not purpose:
            order_id = payment.get('order_id')
            if order_id:
                order_response = requests.get(
                    f'https://connect.squareup.com/v2/orders/{order_id}',
                    headers=headers,
                    timeout=30
                )
                if order_response.status_code == 200:
                    order = order_response.json().get('order', {})
                    metadata = order.get('metadata', {})
                    purpose = metadata.get('purpose')
        
        if purpose == 'gift_card':
            return handle_gift_card_payment(payment_id, amount, metadata, gift_card_id)
        elif purpose == 'donation':
            return handle_donation_payment(payment_id, amount, metadata)
        elif purpose == 'store_credit':
            return handle_store_credit_payment(payment_id, amount, metadata)
        else:
            return jsonify({
                'status': 'success',
                'message': f'Payment confirmed for {purpose or "unknown purpose"}',
                'payment_id': payment_id,
                'amount': amount,
                'purpose': purpose
            })
        
    except Exception as e:
        app.logger.error(f"Confirm payment error: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


def handle_gift_card_payment(payment_id, amount, metadata, gift_card_id=None):
    """Create a gift card from a confirmed payment."""
    try:
        import random, string
        
        if not gift_card_id:
            gift_card_id = metadata.get('gift_card_id')
        if not gift_card_id:
            random_part = ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
            gift_card_id = f"GIFT-{random_part}"
        
        recipient = metadata.get('recipient', '')
        sender = metadata.get('sender', '')
        message = metadata.get('message', '')
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT id FROM accounts WHERE code = ?', ('2015',))
        payable = cursor.fetchone()
        cursor.execute('SELECT id FROM accounts WHERE code = ?', ('1015',))
        cash = cursor.fetchone()
        
        if not payable or not cash:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Required accounts not found'}), 500
        
        amount_cents = int(round(amount * 100))
        today = datetime.now().strftime('%Y-%m-%d')
        
        recipient_display = recipient if recipient else 'Bearer'
        desc = f"{gift_card_id} | {recipient_display} | ${amount:.2f} gift card purchased online"
        
        cursor.execute('''
            INSERT INTO journal_entries (transaction_date, description, source_type, source_id)
            VALUES (?, ?, ?, ?)
        ''', (today, desc, 'gift_card', gift_card_id))
        entry_id = cursor.lastrowid
        
        cursor.execute('''
            INSERT INTO journal_lines (journal_entry_id, account_id, debit_amount, credit_amount)
            VALUES (?, ?, ?, ?)
        ''', (entry_id, cash['id'], amount_cents, 0))
        
        cursor.execute('''
            INSERT INTO journal_lines (journal_entry_id, account_id, debit_amount, credit_amount)
            VALUES (?, ?, ?, ?)
        ''', (entry_id, payable['id'], 0, amount_cents))
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'purpose': 'gift_card',
            'gift_card_id': gift_card_id,
            'amount': amount,
            'entry_id': entry_id,
            'recipient': recipient,
            'sender': sender,
            'message': message
        })
        
    except Exception as e:
        app.logger.error(f"Handle gift card payment error: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

def handle_donation_payment(payment_id, amount, metadata):
    """Handle a donation payment."""
    try:
        campaign = metadata.get('campaign', 'general')
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT id FROM accounts WHERE code = ?', ('2015',))
        payable = cursor.fetchone()
        cursor.execute('SELECT id FROM accounts WHERE code = ?', ('1015',))
        cash = cursor.fetchone()
        
        if not payable or not cash:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Required accounts not found'}), 500
        
        amount_cents = int(round(amount * 100))
        today = datetime.now().strftime('%Y-%m-%d')
        
        cursor.execute('''
            INSERT INTO journal_entries (transaction_date, description, source_type, source_id)
            VALUES (?, ?, ?, ?)
        ''', (today, f"BERNIE | ISSUE | Donation - ${amount:.2f} ({campaign})", 'bernie_donation', payment_id))
        entry_id = cursor.lastrowid
        
        cursor.execute('''
            INSERT INTO journal_lines (journal_entry_id, account_id, debit_amount, credit_amount)
            VALUES (?, ?, ?, ?)
        ''', (entry_id, cash['id'], amount_cents, 0))
        
        cursor.execute('''
            INSERT INTO journal_lines (journal_entry_id, account_id, debit_amount, credit_amount)
            VALUES (?, ?, ?, ?)
        ''', (entry_id, payable['id'], 0, amount_cents))
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'purpose': 'donation',
            'campaign': campaign,
            'amount': amount,
            'entry_id': entry_id
        })
        
    except Exception as e:
        app.logger.error(f"Handle donation payment error: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


def handle_store_credit_payment(payment_id, amount, metadata):
    """Handle a store credit purchase."""
    try:
        debtor_name = metadata.get('debtor_name', '').upper()
        if not debtor_name:
            return jsonify({'status': 'error', 'error': 'debtor_name required for store credit'}), 400
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT id FROM accounts WHERE code = ?', ('2015',))
        payable = cursor.fetchone()
        cursor.execute('SELECT id FROM accounts WHERE code = ?', ('1015',))
        cash = cursor.fetchone()
        
        if not payable or not cash:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Required accounts not found'}), 500
        
        credit_value = amount * 1.5
        amount_cents = int(round(credit_value * 100))
        today = datetime.now().strftime('%Y-%m-%d')
        
        cursor.execute('''
            INSERT INTO journal_entries (transaction_date, description, source_type, source_id)
            VALUES (?, ?, ?, ?)
        ''', (today, f"{debtor_name} | ISSUE | Store credit - ${credit_value:.2f} (cash paid ${amount:.2f})", 'store_credit', payment_id))
        entry_id = cursor.lastrowid
        
        cursor.execute('''
            INSERT INTO journal_lines (journal_entry_id, account_id, debit_amount, credit_amount)
            VALUES (?, ?, ?, ?)
        ''', (entry_id, payable['id'], amount_cents, 0))
        
        cursor.execute('SELECT id FROM accounts WHERE code = ?', ('4050',))
        credit_account = cursor.fetchone()
        if not credit_account:
            cursor.execute('SELECT id FROM accounts WHERE code = ?', ('4000',))
            credit_account = cursor.fetchone()
        
        if credit_account:
            cursor.execute('''
                INSERT INTO journal_lines (journal_entry_id, account_id, debit_amount, credit_amount)
                VALUES (?, ?, ?, ?)
            ''', (entry_id, credit_account['id'], 0, amount_cents))
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'purpose': 'store_credit',
            'debtor_name': debtor_name,
            'credit_value': credit_value,
            'cash_paid': amount,
            'entry_id': entry_id
        })
        
    except Exception as e:
        app.logger.error(f"Handle store credit payment error: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

    """Generate blank gift card codes (not activated, no balance)."""
    try:
        data = request.json
        count = data.get('count', 10)
        
        if count < 1 or count > 100:
            return jsonify({'status': 'error', 'error': 'Count must be between 1 and 100'}), 400
        
        import random
        import string
        
        codes = []
        for i in range(count):
            random_part = ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
            code = f"GIFT-{random_part}"
            codes.append(code)
        
        return jsonify({
            'status': 'success',
            'codes': codes,
            'count': len(codes)
        })
        
    except Exception as e:
        app.logger.error(f"Generate blank gift cards error: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

import time

@app.route('/api/refund/process', methods=['POST', 'OPTIONS'])
@login_required
@role_required(['admin'])
def process_refund():
    if request.method == 'OPTIONS':
        response = jsonify({'status': 'ok'})
        response.headers.add('Access-Control-Allow-Origin', 'http://localhost:8000')
        response.headers.add('Access-Control-Allow-Headers', 'Content-Type,Authorization')
        response.headers.add('Access-Control-Allow-Methods', 'DELETE, GET, OPTIONS, PATCH, POST, PUT')
        response.headers.add('Access-Control-Allow-Credentials', 'true')
        return response, 200

    try:
        data = request.json
        record_ids = data.get('record_ids', [])
        reason = data.get('reason', 'Customer refund')
        mode = data.get('mode', 'restock')

        if not record_ids:
            return jsonify({'status': 'error', 'error': 'No records selected'}), 400

        conn = get_db()
        cursor = conn.cursor()

        placeholders = ','.join('?' for _ in record_ids)
        cursor.execute(f'''
            SELECT id, status_id FROM records WHERE id IN ({placeholders})
        ''', record_ids)
        records = cursor.fetchall()

        if len(records) != len(record_ids):
            conn.close()
            return jsonify({'status': 'error', 'error': 'Some records not found'}), 404

        for rec in records:
            if rec['status_id'] not in (3, 4):
                conn.close()
                return jsonify({'status': 'error', 'error': f'Record {rec["id"]} is not sold'}), 400

        if mode == 'restock':
            cursor.execute(f'''
                UPDATE records 
                SET status_id = 2, date_sold = NULL, actual_sale_price = NULL
                WHERE id IN ({placeholders})
            ''', record_ids)
            message = f'Restocked {len(record_ids)} record(s)'
        elif mode == 'writeoff':
            cursor.execute(f'DELETE FROM records WHERE id IN ({placeholders})', record_ids)
            message = f'Written off {len(record_ids)} record(s)'
        else:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Invalid mode'}), 400

        conn.commit()
        conn.close()

        return jsonify({
            'status': 'success',
            'message': message,
            'mode': mode,
            'count': len(record_ids)
        })

    except Exception as e:
        app.logger.error(f"Refund error: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/purchases', methods=['POST'])
@login_required
@role_required(['admin'])
def create_purchase():
    """Create a new purchase draft (no status column)."""
    try:
        data = request.get_json() or {}
        seller_name = data.get('seller_name', 'New Purchase')
        seller_contact = data.get('seller_contact', '')
        description = data.get('description', 'New inventory purchase')

        conn = get_db()
        cursor = conn.cursor()

        cursor.execute('''
            INSERT INTO purchases (seller_name, seller_contact, description, created_at, updated_at)
            VALUES (?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
        ''', (seller_name, seller_contact, description))
        purchase_id = cursor.lastrowid

        from datetime import datetime
        cursor.execute('''
            INSERT INTO journal_entries (transaction_date, description, source_type, source_id)
            VALUES (?, ?, ?, ?)
        ''', (
            datetime.now().strftime('%Y-%m-%d'),
            f'Purchase #{purchase_id}',
            'purchase',
            str(purchase_id)
        ))

        conn.commit()
        conn.close()

        return jsonify({
            'status': 'success',
            'message': 'Purchase created',
            'draft_id': purchase_id,
            'purchase_id': purchase_id
        })

    except Exception as e:
        app.logger.error(f"Error creating purchase: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/square/bill-of-sale', methods=['POST'])
@login_required
@role_required(['admin'])
def send_bill_of_sale_to_square():
    """
    Send a bill of sale to Square POS for signature.
    """
    data = request.json
    draft_id = data.get('draft_id')
    seller_name = data.get('seller_name', '')
    offer_amount = data.get('offer_amount', 0)
    records = data.get('records', [])
    
    if not draft_id or not seller_name or offer_amount <= 0:
        return jsonify({'status': 'error', 'error': 'Missing required fields'}), 400
    
    bill_lines = []
    bill_lines.append("PIGSTYLE MUSIC")
    bill_lines.append("====================")
    bill_lines.append("BILL OF SALE")
    bill_lines.append(f"Seller: {seller_name}")
    bill_lines.append("")
    bill_lines.append("ITEMS:")
    bill_lines.append("--------------------")
    
    for record in records:
        artist = record.get('artist', 'Unknown')
        title = record.get('title', 'Unknown')
        price = record.get('price', 0)
        bill_lines.append(f"{artist} - {title}")
        bill_lines.append(f"  ${price:.2f}")
    
    bill_lines.append("--------------------")
    bill_lines.append(f"Total Offer: ${offer_amount:.2f}")
    bill_lines.append("")
    bill_lines.append("Seller Signature: ____________________")
    bill_lines.append("Store Rep: ____________________")
    bill_lines.append("")
    bill_lines.append("---")
    bill_lines.append("PigStyle Music")
    bill_lines.append("Thank you for your business!")
    
    bill_text = "\n".join(bill_lines)
    
    try:
        devices, error = get_terminal_devices()
        if error or not devices:
            return jsonify({'status': 'error', 'error': 'No Square terminal available'}), 400
        
        device_id = devices[0].get('id')
        if device_id and device_id.startswith('device:'):
            device_id = device_id[len('device:'):]
        
        checkout_data = {
            "idempotency_key": str(uuid.uuid4()),
            "checkout": {
                "amount_money": {
                    "amount": 1,
                    "currency": "USD"
                },
                "device_options": {
                    "device_id": device_id
                },
                "reference_id": f"bill_{draft_id}",
                "note": bill_text[:500]
            }
        }
        
        result, error = square_api_request('/v2/terminals/checkouts', method='POST', data=checkout_data)
        
        if error:
            return jsonify({'status': 'error', 'error': f'Square error: {error}'}), 400
        
        return jsonify({
            'status': 'success',
            'message': 'Bill of Sale sent to Square POS',
            'checkout_id': result.get('checkout', {}).get('id'),
            'bill_text': bill_text
        })
        
    except Exception as e:
        app.logger.error(f"Error sending to Square POS: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

 

@app.route('/static/uploads/bills/<path:filename>')
def serve_bill_image(filename):
    """Serve bill of sale images"""
    try:
        if '..' in filename or '/' in filename or '\\' in filename:
            return jsonify({'status': 'error', 'error': 'Invalid filename'}), 400
        
        bills_folder = os.path.join(os.path.dirname(__file__), 'static', 'uploads', 'bills')
        filepath = os.path.join(bills_folder, filename)
        
        if not os.path.exists(filepath):
            return jsonify({'status': 'error', 'error': 'File not found'}), 404
        
        ext = filename.rsplit('.', 1)[1].lower() if '.' in filename else ''
        content_type = {
            'jpg': 'image/jpeg',
            'jpeg': 'image/jpeg',
            'png': 'image/png',
            'gif': 'image/gif',
            'webp': 'image/webp',
            'pdf': 'application/pdf'
        }.get(ext, 'application/octet-stream')
        
        return send_from_directory(
            os.path.dirname(filepath),
            filename,
            mimetype=content_type
        )
    except Exception as e:
        app.logger.error(f"Error serving bill image: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500
 
@app.route('/api/accounting/reconcile/timeline', methods=['GET'])
@login_required
@role_required(['admin'])
def reconcile_timeline():
    account1 = request.args.get('account1', type=int)
    account2 = request.args.get('account2', type=int)
    start = request.args.get('start')
    end = request.args.get('end')

    if not account1 or not account2:
        return jsonify({'status': 'error', 'error': 'Both account IDs required'}), 400
    if account1 == account2:
        return jsonify({'status': 'error', 'error': 'Please select two different accounts'}), 400

    conn = get_db()
    cursor = conn.cursor()

    cursor.execute('SELECT id, name FROM accounts WHERE id IN (?, ?)', (account1, account2))
    accounts = cursor.fetchall()
    account_names = {row['id']: row['name'] for row in accounts}
    if len(account_names) < 2:
        conn.close()
        return jsonify({'status': 'error', 'error': 'One or both accounts not found'}), 404

    query = '''
        SELECT 
            je.transaction_date AS date,
            a.name AS account_name,
            (jl.debit_amount - jl.credit_amount) / 100.0 AS amount,
            je.description
        FROM journal_lines jl
        JOIN journal_entries je ON jl.journal_entry_id = je.id
        JOIN accounts a ON jl.account_id = a.id
        WHERE jl.account_id IN (?, ?)
    '''
    params = [account1, account2]

    if start:
        query += ' AND je.transaction_date >= ?'
        params.append(start)
    if end:
        query += ' AND je.transaction_date <= ?'
        params.append(end)

    query += ' ORDER BY je.transaction_date ASC, je.id ASC'
    cursor.execute(query, params)
    rows = cursor.fetchall()
    conn.close()

    entries = []
    for row in rows:
        entries.append({
            'date': row['date'],
            'account_name': row['account_name'],
            'amount': float(row['amount'] or 0),
            'description': row['description'] or ''
        })

    return jsonify({
        'status': 'success',
        'entries': entries,
        'account1_name': account_names.get(account1, ''),
        'account2_name': account_names.get(account2, '')
    })
 

@app.route('/api/accounting/bank/fnbo', methods=['GET'])
@login_required
@role_required(['admin'])
def bank_fnbo():
    """Fetch FNBO (Plaid) transactions with filtering - FLIP SIGN to match Square convention."""
    search = request.args.get('search', '').strip()
    unprocessed_only = request.args.get('unprocessed_only')

    try:
        plaid_tx = fetch_bank_transactions()
    except Exception as e:
        return jsonify({'status': 'error', 'error': str(e)}), 500

    for tx in plaid_tx:
        tx['amount'] = -tx['amount']

    if search:
        search_lower = search.lower()
        plaid_tx = [t for t in plaid_tx if search_lower in t['description'].lower()]

    conn = get_db()
    cursor = conn.cursor()
    for tx in plaid_tx:
        cursor.execute('SELECT id FROM journal_entries WHERE source_type = ? AND source_id = ?', ('plaid', tx['id']))
        entry = cursor.fetchone()
        tx['processed'] = entry is not None
        tx['source_type'] = 'plaid'
        tx['account_id'] = None
        if entry:
            cursor.execute('''
                SELECT jl.account_id
                FROM journal_lines jl
                WHERE jl.journal_entry_id = ?
                AND (jl.debit_amount > 0 OR jl.credit_amount > 0)
                AND jl.account_id != (
                    SELECT id FROM accounts WHERE code IN ('1010', '1011', '1015', '1020', '1025', '1030')
                    LIMIT 1
                )
                LIMIT 1
            ''', (entry['id'],))
            line = cursor.fetchone()
            if line:
                tx['account_id'] = line['account_id']
    conn.close()

    if unprocessed_only is not None:
        filter_unprocessed = unprocessed_only.lower() == 'true'
        if filter_unprocessed:
            plaid_tx = [t for t in plaid_tx if not t['processed']]
        else:
            plaid_tx = [t for t in plaid_tx if t['processed']]

    total = len(plaid_tx)
    unprocessed = len([t for t in plaid_tx if not t['processed']])

    return jsonify({
        'status': 'success',
        'transactions': plaid_tx,
        'total_count': total,
        'unprocessed_count': unprocessed
    })

@app.route('/api/accounting/bank/bluevine', methods=['GET'])
@login_required
@role_required(['admin'])
def bank_bluevine():
    """Fetch Bluevine (historic) transactions with filtering - FLIP SIGN to match Square convention."""
    search = request.args.get('search', '').strip()
    unprocessed_only = request.args.get('unprocessed_only')

    conn = get_db()
    cursor = conn.cursor()

    query = '''
        SELECT id, transaction_date as date, amount, description, processed, source
        FROM bank_transactions
        WHERE 1=1
    '''
    params = []

    if search:
        query += ' AND description LIKE ?'
        params.append(f'%{search}%')

    if unprocessed_only is not None:
        filter_unprocessed = unprocessed_only.lower() == 'true'
        if filter_unprocessed:
            query += ' AND (processed IS NULL OR processed = 0)'
        else:
            query += ' AND processed = 1'

    query += ' ORDER BY transaction_date DESC'
    cursor.execute(query, params)
    rows = cursor.fetchall()
    conn.close()

    transactions = []
    for row in rows:
        source_val = row['source'] if row['source'] else 'csv_import'
        mapped_source = 'historic' if source_val in ('csv_import', 'historic') else source_val
        amount = row['amount'] / 100.0
        flipped_amount = -amount
        
        processed = bool(row['processed']) if row['processed'] is not None else False
        account_id = None
        if processed:
            conn2 = get_db()
            cur2 = conn2.cursor()
            cur2.execute('''
                SELECT jl.account_id
                FROM journal_entries je
                JOIN journal_lines jl ON jl.journal_entry_id = je.id
                WHERE je.source_type = ? AND je.source_id = ?
                AND jl.debit_amount > 0
            ''', (mapped_source, str(row['id'])))
            line = cur2.fetchone()
            conn2.close()
            if line:
                account_id = line['account_id']
        
        transactions.append({
            'id': row['id'],
            'date': row['date'],
            'amount': flipped_amount,
            'description': row['description'],
            'category': '',
            'processed': processed,
            'source_type': mapped_source,
            'account_id': account_id
        })

    total = len(transactions)
    unprocessed = len([t for t in transactions if not t['processed']])

    return jsonify({
        'status': 'success',
        'transactions': transactions,
        'total_count': total,
        'unprocessed_count': unprocessed
    })


@app.route('/api/accounting/bank/square', methods=['GET'])
@login_required
@role_required(['admin'])
def bank_square():
    """Fetch Square transactions with filtering."""
    search = request.args.get('search', '').strip()
    unprocessed_only = request.args.get('unprocessed_only')

    from datetime import datetime, timedelta
    import requests

    access_token = os.environ.get('SQUARE_ACCESS_TOKEN')
    if not access_token:
        return jsonify({'status': 'error', 'error': 'SQUARE_ACCESS_TOKEN not configured'}), 500

    headers = {
        'Authorization': f'Bearer {access_token}',
        'Content-Type': 'application/json',
        'Square-Version': '2026-01-22'
    }

    end_date = datetime.now()
    start_date = end_date - timedelta(days=730)
    url = 'https://connect.squareup.com/v2/payments'
    params = {
        'begin_time': start_date.strftime('%Y-%m-%dT%H:%M:%SZ'),
        'end_time': end_date.strftime('%Y-%m-%dT%H:%M:%SZ'),
        'limit': 100
    }

    try:
        response = requests.get(url, headers=headers, params=params, timeout=30)
        if response.status_code != 200:
            return jsonify({'status': 'error', 'error': f'Square API error: {response.status_code}'}), response.status_code
        data = response.json()
    except Exception as e:
        return jsonify({'status': 'error', 'error': f'Failed to fetch Square payments: {str(e)}'}), 500

    payments = data.get('payments', [])
    transactions = []

    conn = get_db()
    cursor = conn.cursor()

    for p in payments:
        if p.get('status') != 'COMPLETED':
            continue
        amount = p.get('amount_money', {}).get('amount', 0) / 100.0
        if amount == 0:
            continue
        settled_at = p.get('updated_at') or p.get('created_at', '')
        date_str = settled_at.split('T')[0] if settled_at else datetime.now().strftime('%Y-%m-%d')

        cursor.execute('SELECT id FROM journal_entries WHERE source_type = ? AND source_id = ?', ('square', p['id']))
        entry = cursor.fetchone()
        processed = entry is not None
        account_id = None
        if processed:
            cursor.execute('''
                SELECT jl.account_id
                FROM journal_lines jl
                WHERE jl.journal_entry_id = ?
                AND (jl.debit_amount > 0 OR jl.credit_amount > 0)
                AND jl.account_id != (
                    SELECT id FROM accounts WHERE code IN ('1010', '1011', '1015', '1020', '1025', '1030')
                    LIMIT 1
                )
                LIMIT 1
            ''', (entry['id'],))
            line = cursor.fetchone()
            if line:
                account_id = line['account_id']

        transactions.append({
            'id': p['id'],
            'date': date_str,
            'amount': amount,
            'description': f"Square Payment: {p.get('id', '')}",
            'category': 'Payment',
            'processed': processed,
            'source_type': 'square',
            'account_id': account_id
        })

    conn.close()

    if search:
        search_lower = search.lower()
        transactions = [t for t in transactions if search_lower in t['description'].lower()]

    if unprocessed_only is not None:
        filter_unprocessed = unprocessed_only.lower() == 'true'
        if filter_unprocessed:
            transactions = [t for t in transactions if not t['processed']]
        else:
            transactions = [t for t in transactions if t['processed']]

    total = len(transactions)
    unprocessed = len([t for t in transactions if not t['processed']])

    return jsonify({
        'status': 'success',
        'transactions': transactions,
        'total_count': total,
        'unprocessed_count': unprocessed
    })

# ==================== ACCOUNTING: SALE ENTRY ====================

@app.route('/api/accounting/sale', methods=['POST'])
@login_required
@role_required(['admin'])
def accounting_create_sale():
    """Create a sale journal entry from checkout"""
    try:
        data = request.json
        if not data:
            return jsonify({'status': 'error', 'error': 'No data provided'}), 400
        
        order_id = data.get('order_id')
        payment_method = data.get('payment_method', 'cash')
        total_amount = float(data.get('total_amount', 0))
        items = data.get('items', [])
        transaction_date = data.get('transaction_date', datetime.now().strftime('%Y-%m-%d'))
        
        if not order_id:
            return jsonify({'status': 'error', 'error': 'order_id required'}), 400
        if total_amount <= 0:
            return jsonify({'status': 'error', 'error': 'total_amount must be greater than 0'}), 400
        if not items:
            return jsonify({'status': 'error', 'error': 'items required'}), 400
        
        conn = get_db()
        cursor = conn.cursor()
        
        account_map = {
            'cash': {'debit': '1015', 'credit': '4001'},
            'square': {'debit': '1030', 'credit': '4000'},
            'paypal': {'debit': '1020', 'credit': '4003'},
            'discogs': {'debit': '1020', 'credit': '4003'},
            'giftcard': {'debit': '2015', 'credit': '4001'},
            'store_credit': {'debit': '2015', 'credit': '4001'}
        }
        
        mapping = account_map.get(payment_method, account_map['cash'])
        
        cursor.execute('SELECT id FROM accounts WHERE code = ?', (mapping['debit'],))
        debit_account = cursor.fetchone()
        cursor.execute('SELECT id FROM accounts WHERE code = ?', (mapping['credit'],))
        credit_account = cursor.fetchone()
        
        if not debit_account or not credit_account:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Required accounts not found'}), 500
        
        amount_cents = int(round(total_amount * 100))
        
        cursor.execute('''
            INSERT INTO journal_entries (transaction_date, description, source_type, source_id)
            VALUES (?, ?, ?, ?)
        ''', (transaction_date, f"Sale - Order {order_id} - {payment_method}", 'order', str(order_id)))
        entry_id = cursor.lastrowid
        
        cursor.execute('''
            INSERT INTO journal_lines (journal_entry_id, account_id, debit_amount, credit_amount)
            VALUES (?, ?, ?, ?)
        ''', (entry_id, debit_account['id'], amount_cents, 0))
        
        cursor.execute('''
            INSERT INTO journal_lines (journal_entry_id, account_id, debit_amount, credit_amount)
            VALUES (?, ?, ?, ?)
        ''', (entry_id, credit_account['id'], 0, amount_cents))
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'message': 'Sale entry created',
            'entry_id': entry_id,
            'order_id': order_id
        })
        
    except Exception as e:
        app.logger.error(f"Sale entry error: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

 
  
 

@role_required(['admin'])
def accounting_reconciliation_report():
    """Get full reconciliation report"""
    try:
        date_from = request.args.get('date_from')
        date_to = request.args.get('date_to')
        
        conn = get_db()
        cursor = conn.cursor()
        
        query = '''
            SELECT 
                r.*,
                bt.transaction_date as bank_date,
                bt.amount as bank_amount,
                bt.description as bank_description,
                je.transaction_date as batch_date,
                je.description as batch_description,
                je.source_id as batch_source_id
            FROM reconciliation r
            LEFT JOIN bank_transactions bt ON r.bank_transaction_id = bt.id
            LEFT JOIN journal_entries je ON r.square_batch_id = je.id
            WHERE 1=1
        '''
        params = []
        
        if date_from:
            query += ' AND r.reconciliation_date >= ?'
            params.append(date_from)
        if date_to:
            query += ' AND r.reconciliation_date <= ?'
            params.append(date_to)
        
        query += ' ORDER BY r.reconciliation_date DESC'
        
        cursor.execute(query, params)
        rows = cursor.fetchall()
        
        reconciliations = []
        for row in rows:
            reconciliations.append({
                'id': row['id'],
                'bank_transaction_id': row['bank_transaction_id'],
                'square_batch_id': row['square_batch_id'],
                'amount': float(row['amount']) if row['amount'] else 0,
                'reconciliation_date': row['reconciliation_date'],
                'status': row['status'],
                'notes': row['notes'],
                'bank_date': row['bank_date'],
                'bank_amount': float(row['bank_amount']) if row['bank_amount'] else 0,
                'bank_description': row['bank_description'],
                'batch_date': row['batch_date'],
                'batch_description': row['batch_description'],
                'batch_source_id': row['batch_source_id']
            })
        
        cursor.execute('''
            SELECT 
                COUNT(*) as total_reconciled,
                COALESCE(SUM(amount), 0) as total_amount
            FROM reconciliation
        ''')
        stats = cursor.fetchone()
        
        cursor.execute('''
            SELECT COUNT(*) as count, COALESCE(SUM(jl.debit_amount) / 100.0, 0) as amount
            FROM journal_entries je
            JOIN journal_lines jl ON jl.journal_entry_id = je.id
            WHERE je.source_type = 'order' 
            AND (je.reconciled IS NULL OR je.reconciled = 0)
            AND jl.debit_amount > 0
        ''')
        unreconciled_sales = cursor.fetchone()
        
        cursor.execute('''
            SELECT COUNT(*) as count, COALESCE(SUM(jl.debit_amount) / 100.0, 0) as amount
            FROM journal_entries je
            JOIN journal_lines jl ON jl.journal_entry_id = je.id
            WHERE je.source_type = 'square_batch' 
            AND (je.reconciled IS NULL OR je.reconciled = 0)
            AND jl.debit_amount > 0
        ''')
        unreconciled_batches = cursor.fetchone()
        
        conn.close()
        
        return jsonify({
            'status': 'success',
            'reconciliations': reconciliations,
            'summary': {
                'total_reconciled': stats['total_reconciled'] or 0,
                'total_amount': float(stats['total_amount'] or 0),
                'unreconciled_sales': {
                    'count': unreconciled_sales['count'] or 0,
                    'amount': float(unreconciled_sales['amount'] or 0)
                },
                'unreconciled_batches': {
                    'count': unreconciled_batches['count'] or 0,
                    'amount': float(unreconciled_batches['amount'] or 0)
                }
            },
            'date_from': date_from,
            'date_to': date_to
        })
        
    except Exception as e:
        app.logger.error(f"Reconciliation report error: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/accounting/reconcile/init', methods=['GET'])
@login_required
@role_required(['admin'])
def accounting_reconcile_init():
    """
    Initialize reconciliation: fetch Square transactions, fetch bank transactions
    (both Plaid and Historic), and auto-match them.
    """
    from datetime import datetime, timedelta
    import requests
    
    conn = get_db()
    cursor = conn.cursor()
    
    access_token = os.environ.get('SQUARE_ACCESS_TOKEN')
    if not access_token:
        app.logger.error("[RECONCILE] SQUARE_ACCESS_TOKEN not configured")
        return jsonify({'status': 'error', 'error': 'SQUARE_ACCESS_TOKEN not configured'}), 500
    
    headers = {
        'Authorization': f'Bearer {access_token}',
        'Content-Type': 'application/json',
        'Square-Version': '2026-01-22'
    }
    
    end_date = datetime.now()
    start_date = end_date - timedelta(days=730)
    
    url = 'https://connect.squareup.com/v2/payments'
    params = {
        'begin_time': start_date.strftime('%Y-%m-%dT%H:%M:%SZ'),
        'end_time': end_date.strftime('%Y-%m-%dT%H:%M:%SZ'),
        'limit': 100
    }
    
    app.logger.info(f"[SQUARE] Fetching payments from {params['begin_time']} to {params['end_time']}")
    
    try:
        response = requests.get(url, headers=headers, params=params, timeout=30)
    except requests.exceptions.RequestException as e:
        app.logger.error(f"[SQUARE] Request failed: {e}")
        return jsonify({'status': 'error', 'error': str(e)}), 500
    
    app.logger.info(f"[SQUARE] Response status: {response.status_code}")
    
    if response.status_code != 200:
        app.logger.error(f"[SQUARE] API error: {response.status_code} - {response.text[:200]}")
        return jsonify({'status': 'error', 'error': f"Square API error: {response.status_code}"}), 500
    
    data = response.json()
    payments = data.get('payments', [])
    square_found = len(payments)
    
    app.logger.info(f"[SQUARE] Found {square_found} payments")
    
    cursor.execute('SELECT id FROM accounts WHERE code = ?', ('1030',))
    square_account = cursor.fetchone()
    if not square_account:
        conn.close()
        return jsonify({'status': 'error', 'error': "Account with code '1030' (Square Asset) not found"}), 500
    
    cursor.execute('SELECT id FROM accounts WHERE code = ?', ('4000',))
    revenue_account = cursor.fetchone()
    if not revenue_account:
        conn.close()
        return jsonify({'status': 'error', 'error': "Account with code '4000' (Sales Revenue - Square) not found"}), 500
    
    square_imported = 0
    for payment in payments:
        if payment.get('status') != 'COMPLETED':
            continue
            
        batch_id = payment.get('id')
        if not batch_id:
            continue
        
        cursor.execute('SELECT id FROM journal_entries WHERE source_type = "square_batch" AND source_id = ?', (batch_id,))
        if cursor.fetchone():
            continue
        
        amount_money = payment.get('amount_money', {})
        amount = amount_money.get('amount', 0) / 100.0
        if amount <= 0:
            continue
        
        settled_at = payment.get('updated_at') or payment.get('created_at', '')
        date_str = settled_at.split('T')[0] if settled_at else datetime.now().strftime('%Y-%m-%d')
        
        amount_cents = int(round(amount * 100))
        
        cursor.execute('''
            INSERT INTO journal_entries (transaction_date, description, source_type, source_id)
            VALUES (?, ?, ?, ?)
        ''', (date_str, f"Square Batch {batch_id}", 'square_batch', str(batch_id)))
        entry_id = cursor.lastrowid
        
        cursor.execute('''
            INSERT INTO journal_lines (journal_entry_id, account_id, debit_amount, credit_amount)
            VALUES (?, ?, ?, ?)
        ''', (entry_id, square_account['id'], amount_cents, 0))
        
        cursor.execute('''
            INSERT INTO journal_lines (journal_entry_id, account_id, debit_amount, credit_amount)
            VALUES (?, ?, ?, ?)
        ''', (entry_id, revenue_account['id'], 0, amount_cents))
        
        square_imported += 1
    
    conn.commit()
    app.logger.info(f"[RECONCILE] ✅ Imported {square_imported} Square batches")
    
    plaid_transactions = []
    try:
        plaid_tx = fetch_bank_transactions()
        for tx in plaid_tx:
            tx['source_type'] = 'plaid'
            tx['processed'] = False
        plaid_transactions = plaid_tx
        app.logger.info(f"[RECONCILE] Fetched {len(plaid_transactions)} Plaid transactions")
    except Exception as e:
        app.logger.warning(f"[RECONCILE] Could not fetch Plaid transactions: {e}")
        plaid_transactions = []
    
    conn2 = get_db()
    cur2 = conn2.cursor()
    cur2.execute('''
        SELECT id, transaction_date as date, amount, description, processed, source
        FROM bank_transactions
        ORDER BY transaction_date DESC
    ''')
    historic_rows = cur2.fetchall()
    conn2.close()
    
    historic_transactions = []
    for row in historic_rows:
        source_val = row['source'] if row['source'] else 'csv_import'
        mapped_source = 'historic' if source_val in ('csv_import', 'historic') else source_val
        historic_transactions.append({
            'id': row['id'],
            'date': row['date'],
            'amount': row['amount'] / 100.0,
            'description': row['description'],
            'processed': bool(row['processed']) if row['processed'] is not None else False,
            'source_type': mapped_source
        })
    
    app.logger.info(f"[RECONCILE] Fetched {len(historic_transactions)} Historic transactions")
    
    all_bank_transactions = plaid_transactions + historic_transactions
    app.logger.info(f"[RECONCILE] Total bank transactions: {len(all_bank_transactions)}")
    
    cursor.execute('''
        SELECT je.id, je.transaction_date, je.source_id,
               COALESCE(jl.debit_amount, 0) / 100.0 as amount,
               je.reconciled,
               je.bank_transaction_id
        FROM journal_entries je
        JOIN journal_lines jl ON jl.journal_entry_id = je.id
        WHERE je.source_type = 'square_batch'
          AND jl.debit_amount > 0
        ORDER BY je.transaction_date DESC
    ''')
    square_batches = cursor.fetchall()
    
    batches_list = []
    total_batches_amount = 0
    for b in square_batches:
        amount = float(b['amount'])
        total_batches_amount += amount
        batches_list.append({
            'id': b['id'],
            'date': b['transaction_date'],
            'amount': amount,
            'source_id': b['source_id'],
            'reconciled': bool(b['reconciled']) if b['reconciled'] is not None else False,
            'bank_transaction_id': b['bank_transaction_id']
        })
    
    app.logger.info(f"[RECONCILE] Found {len(batches_list)} Square batches in journal_entries")
    
    cursor.execute('''
        SELECT je.id, je.transaction_date, je.source_id, 
               COALESCE(jl.debit_amount, 0) / 100.0 as amount,
               je.reconciled,
               je.bank_transaction_id
        FROM journal_entries je
        JOIN journal_lines jl ON jl.journal_entry_id = je.id
        WHERE je.source_type IN ('order', 'record') 
          AND jl.debit_amount > 0
        ORDER BY je.transaction_date DESC
    ''')
    sales = cursor.fetchall()
    
    sales_list = []
    total_sales_amount = 0
    for s in sales:
        amount = float(s['amount'])
        total_sales_amount += amount
        sales_list.append({
            'id': s['id'],
            'date': s['transaction_date'],
            'amount': amount,
            'source_id': s['source_id'],
            'status': 'matched' if s['reconciled'] else 'pending',
            'bank_transaction_id': s['bank_transaction_id']
        })
    
    app.logger.info(f"[RECONCILE] Found {len(sales_list)} sales (orders + records)")
    
    matched_count = 0
    
    cursor.execute('''
        SELECT je.id, je.transaction_date, 
               COALESCE(jl.debit_amount, 0) / 100.0 as amount,
               je.source_id
        FROM journal_entries je
        JOIN journal_lines jl ON jl.journal_entry_id = je.id
        WHERE je.source_type = 'square_batch' 
          AND jl.debit_amount > 0
          AND (je.reconciled IS NULL OR je.reconciled = 0)
        ORDER BY je.transaction_date DESC
    ''')
    unreconciled_batches = cursor.fetchall()
    
    unreconciled_deposits = []
    for tx in all_bank_transactions:
        if tx.get('amount', 0) > 0 and not tx.get('processed', False):
            cursor.execute('SELECT id FROM reconciliation_matches WHERE bank_transaction_id = ?', (tx.get('id'),))
            if not cursor.fetchone():
                unreconciled_deposits.append({
                    'id': tx.get('id'),
                    'date': tx.get('date', ''),
                    'amount': abs(float(tx.get('amount', 0)))
                })
    
    app.logger.info(f"[RECONCILE] Found {len(unreconciled_batches)} unreconciled batches and {len(unreconciled_deposits)} unreconciled deposits")
    
    for batch in unreconciled_batches:
        batch_date_str = batch['transaction_date']
        if isinstance(batch_date_str, str):
            batch_date_str = batch_date_str.split('T')[0] if 'T' in batch_date_str else batch_date_str
            try:
                batch_date = datetime.strptime(batch_date_str, '%Y-%m-%d')
            except ValueError:
                continue
        else:
            batch_date = batch_date_str
        
        batch_amount = batch['amount']
        
        for deposit in unreconciled_deposits:
            dep_date_str = deposit['date']
            if isinstance(dep_date_str, str):
                dep_date_str = dep_date_str.split('T')[0] if 'T' in dep_date_str else dep_date_str
                try:
                    dep_date = datetime.strptime(dep_date_str, '%Y-%m-%d')
                except ValueError:
                    continue
            else:
                dep_date = dep_date_str
            
            delta = abs((batch_date - dep_date).days)
            if delta <= 3 and abs(deposit['amount'] - batch_amount) < 0.01:
                cursor.execute('''
                    INSERT INTO reconciliation_matches (square_batch_id, bank_transaction_id, amount, reconciliation_date, status)
                    VALUES (?, ?, ?, ?, ?)
                ''', (batch['id'], deposit['id'], batch_amount, datetime.now().strftime('%Y-%m-%d'), 'matched'))
                
                cursor.execute('''
                    UPDATE journal_entries 
                    SET reconciled = 1, bank_transaction_id = ?
                    WHERE id = ?
                ''', (deposit['id'], batch['id']))
                
                matched_count += 1
                unreconciled_deposits = [d for d in unreconciled_deposits if d['id'] != deposit['id']]
                break
    
    conn.commit()
    
    final_deposits = []
    for tx in all_bank_transactions:
        cursor.execute('SELECT id FROM reconciliation_matches WHERE bank_transaction_id = ?', (tx.get('id'),))
        matched = cursor.fetchone() is not None
        
        account_id = tx.get('account_id')
        if not account_id and tx.get('processed'):
            cursor.execute('''
                SELECT jl.account_id
                FROM journal_lines jl
                JOIN journal_entries je ON je.id = jl.journal_entry_id
                WHERE je.source_type = ? AND je.source_id = ?
            ''', (tx.get('source_type', 'historic'), str(tx['id'])))
            line = cursor.fetchone()
            if line:
                account_id = line['account_id']
        
        final_deposits.append({
            'id': tx.get('id'),
            'date': tx.get('date', ''),
            'amount': abs(float(tx.get('amount', 0))),
            'description': tx.get('description', ''),
            'matched': matched,
            'source_type': tx.get('source_type', 'unknown'),
            'processed': tx.get('processed', False),
            'account_id': account_id
        })
    
    cursor.execute('''
        SELECT je.id, je.transaction_date, je.source_id,
               COALESCE(jl.debit_amount, 0) / 100.0 as amount,
               je.reconciled,
               je.bank_transaction_id
        FROM journal_entries je
        JOIN journal_lines jl ON jl.journal_entry_id = je.id
        WHERE je.source_type = 'square_batch'
          AND jl.debit_amount > 0
        ORDER BY je.transaction_date DESC
    ''')
    updated_batches = cursor.fetchall()
    
    final_batches = []
    for b in updated_batches:
        final_batches.append({
            'id': b['id'],
            'date': b['transaction_date'],
            'amount': float(b['amount']),
            'source_id': b['source_id'],
            'reconciled': bool(b['reconciled']) if b['reconciled'] is not None else False,
            'bank_transaction_id': b['bank_transaction_id']
        })
    
    cursor.execute('''
        SELECT je.id, je.transaction_date, je.source_type,
               COALESCE(jl.debit_amount, 0) / 100.0 as amount,
               je.source_id
        FROM journal_entries je
        JOIN journal_lines jl ON jl.journal_entry_id = je.id
        WHERE je.source_type IN ('order', 'record', 'square_batch')
          AND jl.debit_amount > 0
          AND (je.reconciled IS NULL OR je.reconciled = 0)
        ORDER BY je.transaction_date DESC
    ''')
    unmatched_items = cursor.fetchall()
    
    final_unmatched = []
    for u in unmatched_items:
        final_unmatched.append({
            'id': u['id'],
            'type': u['source_type'],
            'date': u['transaction_date'],
            'amount': float(u['amount']),
            'source_id': u['source_id']
        })
    
    conn.close()
    
    total_sales_final = sum(s['amount'] for s in sales_list)
    total_batches_final = sum(b['amount'] for b in final_batches)
    total_deposits_final = sum(d['amount'] for d in final_deposits)
    variance = total_deposits_final - total_batches_final
    
    return jsonify({
        'status': 'success',
        'summary': {
            'total_sales': len(sales_list),
            'total_sales_amount': total_sales_final,
            'total_batches': len(final_batches),
            'total_batches_amount': total_batches_final,
            'total_deposits': len(final_deposits),
            'total_deposits_amount': total_deposits_final,
            'unmatched_count': len(final_unmatched),
            'variance': variance,
            'matched_count': matched_count,
            'square_imported': square_imported,
            'square_found': square_found,
            'plaid_transactions': len(plaid_transactions),
            'historic_transactions': len(historic_transactions),
            'total_bank_transactions': len(all_bank_transactions)
        },
        'sales': sales_list,
        'batches': final_batches,
        'deposits': final_deposits,
        'unmatched': final_unmatched
    })

@app.route('/api/purchases/<int:purchase_id>', methods=['PUT'])
@login_required
@role_required(['admin'])
def update_purchase(purchase_id):
    """
    Update purchase metadata: seller_name, seller_contact, description.
    """
    try:
        data = request.get_json()
        if not data:
            return jsonify({'status': 'error', 'error': 'No data provided'}), 400

        conn = get_db()
        cursor = conn.cursor()

        cursor.execute('SELECT id FROM purchases WHERE id = ?', (purchase_id,))
        if not cursor.fetchone():
            conn.close()
            return jsonify({'status': 'error', 'error': 'Purchase not found'}), 404

        allowed_fields = ['seller_name', 'seller_contact', 'description']
        updates = []
        values = []

        for field in allowed_fields:
            if field in data and data[field] is not None:
                updates.append(f"{field} = ?")
                values.append(data[field])

        if not updates:
            conn.close()
            return jsonify({'status': 'error', 'error': 'No valid fields to update'}), 400

        values.append(purchase_id)
        query = f"UPDATE purchases SET {', '.join(updates)}, updated_at = CURRENT_TIMESTAMP WHERE id = ?"
        cursor.execute(query, values)
        conn.commit()
        conn.close()

        return jsonify({'status': 'success', 'message': f'Purchase #{purchase_id} updated'})

    except Exception as e:
        app.logger.error(f"Error updating purchase: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/purchases/<int:purchase_id>', methods=['GET'])
@login_required
@role_required(['admin'])
def get_purchase_by_id(purchase_id):
    """Get a single purchase by ID (no status field)."""
    try:
        conn = get_db()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT 
                p.id,
                p.seller_name,
                p.seller_contact,
                p.description,
                p.bill_of_sale_path,
                p.created_at,
                p.updated_at,
                COUNT(r.id) as record_count,
                COALESCE(
                    (SELECT amount / 100.0 
                     FROM journal_entries_simple jes
                     WHERE jes.source_type = 'purchase'
                       AND jes.source_id = CAST(p.id AS TEXT)
                     LIMIT 1), 
                    0
                ) as amount_spent
            FROM purchases p
            LEFT JOIN records r ON r.batch_id = p.id
            WHERE p.id = ?
            GROUP BY p.id
        ''', (purchase_id,))

        purchase = cursor.fetchone()
        conn.close()

        if not purchase:
            return jsonify({'status': 'error', 'error': 'Purchase not found'}), 404

        return jsonify({
            'status': 'success',
            'purchase': {
                'id': purchase['id'],
                'seller_name': purchase['seller_name'],
                'seller_contact': purchase['seller_contact'] or '',
                'description': purchase['description'] or '',
                'bill_of_sale_path': purchase['bill_of_sale_path'],
                'amount_spent': float(purchase['amount_spent'] or 0),
                'created_at': purchase['created_at'],
                'updated_at': purchase['updated_at'],
                'record_count': purchase['record_count'] or 0
            }
        })

    except Exception as e:
        app.logger.error(f"Error getting purchase: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/purchases/<int:purchase_id>/bill', methods=['POST'])
@login_required
@role_required(['admin'])
def upload_purchase_bill(purchase_id):
    try:
        if 'bill_image' not in request.files:
            return jsonify({'status': 'error', 'error': 'No file uploaded'}), 400

        file = request.files['bill_image']
        if file.filename == '':
            return jsonify({'status': 'error', 'error': 'No file selected'}), 400

        allowed_extensions = {'png', 'jpg', 'jpeg', 'gif', 'webp', 'pdf'}
        ext = file.filename.rsplit('.', 1)[-1].lower() if '.' in file.filename else ''
        if ext not in allowed_extensions:
            return jsonify({
                'status': 'error',
                'error': f'File type not allowed. Allowed: {", ".join(allowed_extensions)}'
            }), 400

        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('SELECT id FROM purchases WHERE id = ?', (purchase_id,))
        if not cursor.fetchone():
            conn.close()
            return jsonify({'status': 'error', 'error': 'Purchase not found'}), 404

        import uuid
        from werkzeug.utils import secure_filename
        
        bills_folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', 'uploads', 'bills')
        os.makedirs(bills_folder, exist_ok=True)
        
        filename = secure_filename(f"bill_{purchase_id}_{uuid.uuid4().hex[:8]}.{ext}")
        filepath = os.path.join(bills_folder, filename)
        file.save(filepath)
        
        app.logger.info(f"Bill saved to: {filepath}")

        bill_path = f"/static/uploads/bills/{filename}"

        cursor.execute('''
            UPDATE purchases 
            SET bill_of_sale_path = ?, updated_at = CURRENT_TIMESTAMP 
            WHERE id = ?
        ''', (bill_path, purchase_id))
        conn.commit()
        conn.close()

        return jsonify({
            'status': 'success',
            'message': 'Bill uploaded successfully',
            'bill_path': bill_path
        })

    except Exception as e:
        app.logger.error(f"Error uploading bill: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/static/uploads/bills/<path:filename>')
def serve_bill_file(filename):
    """Serve bill of sale files from the uploads folder"""
    try:
        if '..' in filename or '/' in filename or '\\' in filename:
            return jsonify({'error': 'Invalid filename'}), 400
        
        bills_folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', 'uploads', 'bills')
        
        filepath = os.path.join(bills_folder, filename)
        if not os.path.exists(filepath):
            app.logger.error(f"Bill file not found: {filepath}")
            return jsonify({'error': 'File not found'}), 404
        
        return send_from_directory(bills_folder, filename)
        
    except Exception as e:
        app.logger.error(f"Error serving bill file: {str(e)}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/accounting/reconcile/date-range', methods=['GET'])
@login_required
@role_required(['admin'])
def reconcile_date_range():
    """Get min and max transaction dates for two accounts."""
    account1 = request.args.get('account1', type=int)
    account2 = request.args.get('account2', type=int)

    if not account1 or not account2:
        return jsonify({'status': 'error', 'error': 'Both account IDs required'}), 400
    if account1 == account2:
        return jsonify({'status': 'error', 'error': 'Please select two different accounts'}), 400

    conn = get_db()
    cursor = conn.cursor()

    query = '''
        SELECT MIN(je.transaction_date) as min_date, MAX(je.transaction_date) as max_date
        FROM journal_lines jl
        JOIN journal_entries je ON jl.journal_entry_id = je.id
        WHERE jl.account_id IN (?, ?)
    '''
    cursor.execute(query, (account1, account2))
    row = cursor.fetchone()
    conn.close()

    if not row or not row['min_date'] or not row['max_date']:
        from datetime import datetime, timedelta
        today = datetime.now().date()
        min_date = today - timedelta(days=30)
        max_date = today
    else:
        min_date = row['min_date']
        max_date = row['max_date']

    return jsonify({
        'status': 'success',
        'min_date': min_date,
        'max_date': max_date
    })


@app.route('/api/accounting/reconcile/pairs', methods=['GET'])
@login_required
@role_required(['admin'])
def get_reconcile_pairs():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT r.id, r.account_a_id, r.account_b_id, r.name, r.description,
               a1.code AS account_a_code, a1.name AS account_a_name,
               a2.code AS account_b_code, a2.name AS account_b_name
        FROM reconciliation_accounts r
        JOIN accounts a1 ON r.account_a_id = a1.id
        JOIN accounts a2 ON r.account_b_id = a2.id
        ORDER BY r.created_at DESC
    ''')
    rows = cursor.fetchall()
    conn.close()
    pairs = [{
        'id': row['id'],
        'account_a_id': row['account_a_id'],
        'account_b_id': row['account_b_id'],
        'name': row['name'] or f"{row['account_a_code']} ↔ {row['account_b_code']}",
        'description': row['description'] or '',
        'account_a_name': row['account_a_name'],
        'account_b_name': row['account_b_name']
    } for row in rows]
    return jsonify({'status': 'success', 'pairs': pairs})

@app.route('/api/accounting/reconcile/pairs', methods=['POST'])
@login_required
@role_required(['admin'])
def add_reconcile_pair():
    data = request.json
    account_a = data.get('account_a_id')
    account_b = data.get('account_b_id')
    name = data.get('name', '').strip()
    description = data.get('description', '').strip()
    if not account_a or not account_b:
        return jsonify({'status': 'error', 'error': 'Both account IDs required'}), 400
    if account_a == account_b:
        return jsonify({'status': 'error', 'error': 'Accounts must be different'}), 400

    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute('''
            INSERT INTO reconciliation_accounts (account_a_id, account_b_id, name, description)
            VALUES (?, ?, ?, ?)
        ''', (account_a, account_b, name or None, description or None))
        pair_id = cursor.lastrowid
        conn.commit()
    except sqlite3.IntegrityError:
        conn.close()
        return jsonify({'status': 'error', 'error': 'This pair already exists'}), 400
    conn.close()
    return jsonify({'status': 'success', 'id': pair_id})


@app.route('/api/accounting/reconcile/pairs/<int:pair_id>', methods=['PUT'])
@login_required
@role_required(['admin'])
def update_reconcile_pair(pair_id):
    data = request.json
    name = data.get('name', '').strip()
    description = data.get('description', '').strip()
    if not name and not description:
        return jsonify({'status': 'error', 'error': 'No fields to update'}), 400

    conn = get_db()
    cursor = conn.cursor()
    updates = []
    params = []
    if name:
        updates.append('name = ?')
        params.append(name)
    if description:
        updates.append('description = ?')
        params.append(description)
    params.append(pair_id)
    cursor.execute(f'UPDATE reconciliation_accounts SET {", ".join(updates)} WHERE id = ?', params)
    conn.commit()
    conn.close()
    return jsonify({'status': 'success', 'message': 'Pair updated'})

@app.route('/api/accounting/reconcile/pairs/<int:pair_id>', methods=['DELETE'])
@login_required
@role_required(['admin'])
def delete_reconcile_pair(pair_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('DELETE FROM reconciliation_accounts WHERE id = ?', (pair_id,))
    conn.commit()
    conn.close()
    return jsonify({'status': 'success', 'message': 'Pair deleted'})


@app.route('/api/plaid/paypal/create-link-token', methods=['POST'])
@login_required
@role_required(['admin'])
def plaid_paypal_create_link_token():
    try:
        client_id = os.environ.get('PLAID_CLIENT_ID')
        secret = os.environ.get('PLAID_SECRET')
        env = os.environ.get('PLAID_ENV', 'sandbox')
        
        if not client_id or not secret:
            return jsonify({'status': 'error', 'error': 'Plaid not configured'}), 500
        
        host = plaid.Environment.Production if env == 'production' else plaid.Environment.Sandbox
        configuration = plaid.Configuration(host=host, api_key={'clientId': client_id, 'secret': secret})
        api_client = plaid.ApiClient(configuration)
        client = plaid_api.PlaidApi(api_client)
        
        request = LinkTokenCreateRequest(
            user=LinkTokenCreateRequestUser(client_user_id=str(session['user_id'])),
            client_name="PigStyle Music",
            products=[Products('transactions')],
            country_codes=[CountryCode('US')],
            language='en'
        )
        
        response = client.link_token_create(request)
        return jsonify({'link_token': response['link_token']})
        
    except Exception as e:
        app.logger.error(f"PayPal link token error: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/plaid/paypal/exchange', methods=['POST'])
@login_required
@role_required(['admin'])
def plaid_paypal_exchange():
    try:
        data = request.json
        public_token = data.get('public_token')
        
        if not public_token:
            return jsonify({'status': 'error', 'error': 'public_token required'}), 400
        
        client_id = os.environ.get('PLAID_CLIENT_ID')
        secret = os.environ.get('PLAID_SECRET')
        env = os.environ.get('PLAID_ENV', 'sandbox')
        
        if not client_id or not secret:
            return jsonify({'status': 'error', 'error': 'Plaid not configured'}), 500
        
        host = plaid.Environment.Production if env == 'production' else plaid.Environment.Sandbox
        configuration = plaid.Configuration(host=host, api_key={'clientId': client_id, 'secret': secret})
        api_client = plaid.ApiClient(configuration)
        client = plaid_api.PlaidApi(api_client)
        
        exchange_request = ItemPublicTokenExchangeRequest(public_token=public_token)
        response = client.item_public_token_exchange(exchange_request)
        
        access_token = response['access_token']
        item_id = response['item_id']
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute("INSERT OR IGNORE INTO app_config (config_key, config_value) VALUES ('plaid_paypal_access_token', '')")
        cursor.execute("INSERT OR IGNORE INTO app_config (config_key, config_value) VALUES ('plaid_paypal_item_id', '')")
        cursor.execute("UPDATE app_config SET config_value = ? WHERE config_key = 'plaid_paypal_access_token'", (access_token,))
        cursor.execute("UPDATE app_config SET config_value = ? WHERE config_key = 'plaid_paypal_item_id'", (item_id,))
        
        conn.commit()
        conn.close()
        
        return jsonify({'status': 'success', 'item_id': item_id})
        
    except Exception as e:
        app.logger.error(f"PayPal exchange error: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/accounting/bank/paypal', methods=['GET'])
@login_required
@role_required(['admin'])
def bank_paypal():
    """
    Fetch PayPal transactions via Plaid.
    """
    search = request.args.get('search', '').strip()
    unprocessed_only = request.args.get('unprocessed_only')
    
    app.logger.info(f"[PAYPAL] Fetching transactions, search='{search}', unprocessed_only={unprocessed_only}")
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT config_value FROM app_config WHERE config_key = 'plaid_paypal_access_token'")
    row = cursor.fetchone()
    conn.close()
    
    if not row:
        app.logger.warning("[PAYPAL] No access token found – PayPal not connected")
        return jsonify({
            'status': 'error',
            'error': 'PayPal not connected via Plaid. Please connect your PayPal account.',
            'needs_connection': True
        }), 400
    
    access_token = row['config_value']
    app.logger.info("[PAYPAL] Access token found, fetching transactions")
    
    client = get_plaid_client()
    
    end_date = datetime.now().date()
    start_date = end_date - timedelta(days=90)
    
    plaid_request = TransactionsGetRequest(
        access_token=access_token,
        start_date=start_date,
        end_date=end_date,
        options=TransactionsGetRequestOptions(count=500, offset=0)
    )
    
    try:
        response = client.transactions_get(plaid_request)
        transactions = response['transactions']
        app.logger.info(f"[PAYPAL] Fetched {len(transactions)} transactions from Plaid")
    except plaid.ApiException as e:
        app.logger.error(f"[PAYPAL] Plaid error: {str(e)}")
        return jsonify({
            'status': 'error',
            'error': f'Plaid error: {str(e)}'
        }), 500
    
    all_transactions = []
    for tx in transactions:
        amount = tx['amount']
        display_amount = -amount
        
        all_transactions.append({
            'id': tx['transaction_id'],
            'date': tx['date'],
            'amount': display_amount,
            'description': tx.get('name', ''),
            'category': tx.get('category', [''])[0] if tx.get('category') else '',
            'pending': tx.get('pending', False),
            'source_type': 'paypal'
        })
    
    app.logger.info(f"[PAYPAL] Formatted {len(all_transactions)} transactions, checking processed status")
    
    conn = get_db()
    cursor = conn.cursor()
    
    for tx in all_transactions:
        cursor.execute('''
            SELECT id FROM journal_entries 
            WHERE source_type = 'paypal' AND source_id = ?
        ''', (tx['id'],))
        entry = cursor.fetchone()
        tx['processed'] = entry is not None
        tx['account_id'] = None
        if entry:
            cursor.execute('''
                SELECT jl.account_id
                FROM journal_lines jl
                WHERE jl.journal_entry_id = ?
                AND (jl.debit_amount > 0 OR jl.credit_amount > 0)
                AND jl.account_id != (
                    SELECT id FROM accounts WHERE code IN ('1010', '1011', '1015', '1020', '1025', '1030')
                    LIMIT 1
                )
                LIMIT 1
            ''', (entry['id'],))
            line = cursor.fetchone()
            if line:
                tx['account_id'] = line['account_id']
                app.logger.info(f"[PAYPAL] Transaction {tx['id']} is processed, account_id={tx['account_id']}")
            else:
                app.logger.warning(f"[PAYPAL] Transaction {tx['id']} has journal entry but no non-cash account?")
    
    conn.close()
    
    if search:
        search_lower = search.lower()
        all_transactions = [t for t in all_transactions if search_lower in t['description'].lower()]
    
    if unprocessed_only is not None:
        filter_unprocessed = unprocessed_only.lower() == 'true'
        if filter_unprocessed:
            all_transactions = [t for t in all_transactions if not t.get('processed', False)]
            app.logger.info(f"[PAYPAL] Filtered to {len(all_transactions)} unprocessed transactions")
        else:
            all_transactions = [t for t in all_transactions if t.get('processed', False)]
            app.logger.info(f"[PAYPAL] Filtered to {len(all_transactions)} processed transactions")
    
    total = len(all_transactions)
    unprocessed = len([t for t in all_transactions if not t.get('processed', False)])
    
    app.logger.info(f"[PAYPAL] Returning {total} transactions, {unprocessed} unprocessed")
    
    return jsonify({
        'status': 'success',
        'transactions': all_transactions,
        'total_count': total,
        'unprocessed_count': unprocessed
    })


@app.route('/api/accounting/external/square/balance', methods=['GET', 'OPTIONS'])
def get_square_balance():
    """Fetch the net available balance from Square (gross - fees - refunds - payouts)."""
    if request.method == 'OPTIONS':
        response = jsonify({'status': 'ok'})
        response.headers.add('Access-Control-Allow-Origin', 'http://localhost:8000')
        response.headers.add('Access-Control-Allow-Headers', 'Content-Type,Authorization')
        response.headers.add('Access-Control-Allow-Methods', 'GET,OPTIONS')
        response.headers.add('Access-Control-Allow-Credentials', 'true')
        return response, 200

    if 'user_id' not in session or not session.get('logged_in'):
        response = jsonify({'status': 'error', 'error': 'Authentication required'})
        response.headers.add('Access-Control-Allow-Origin', 'http://localhost:8000')
        response.headers.add('Access-Control-Allow-Credentials', 'true')
        return response, 401

    if session.get('role') != 'admin':
        response = jsonify({'status': 'error', 'error': 'Admin access required'})
        response.headers.add('Access-Control-Allow-Origin', 'http://localhost:8000')
        response.headers.add('Access-Control-Allow-Credentials', 'true')
        return response, 403

    try:
        access_token = os.environ.get('SQUARE_ACCESS_TOKEN')
        if not access_token:
            response = jsonify({'status': 'error', 'error': 'SQUARE_ACCESS_TOKEN not configured'})
            response.headers.add('Access-Control-Allow-Origin', 'http://localhost:8000')
            response.headers.add('Access-Control-Allow-Credentials', 'true')
            return response, 500

        environment = os.environ.get('SQUARE_ENVIRONMENT', 'production')
        base_url = 'https://connect.squareupsandbox.com' if environment == 'sandbox' else 'https://connect.squareup.com'

        headers = {
            'Authorization': f'Bearer {access_token}',
            'Content-Type': 'application/json',
            'Square-Version': '2026-01-22'
        }

        total_net_credits = 0

        payments_url = f'{base_url}/v2/payments'
        params = {'limit': 200, 'status': 'COMPLETED'}

        while payments_url:
            resp = requests.get(payments_url, headers=headers, params=params, timeout=30)
            resp.raise_for_status()
            data = resp.json()

            for payment in data.get('payments', []):
                amount = payment.get('amount_money', {}).get('amount', 0)
                fees = sum(fee.get('amount_money', {}).get('amount', 0) for fee in payment.get('processing_fee', []))
                refunds = payment.get('refunded_money', {}).get('amount', 0)
                total_net_credits += amount - fees - refunds

            cursor = data.get('cursor')
            if cursor:
                params['cursor'] = cursor
            else:
                break

        total_payouts = 0

        payouts_url = f'{base_url}/v2/payouts'
        params = {'limit': 200}

        while payouts_url:
            resp = requests.get(payouts_url, headers=headers, params=params, timeout=30)
            resp.raise_for_status()
            data = resp.json()

            for payout in data.get('payouts', []):
                if payout.get('status') in ('SENT', 'PAID'):
                    total_payouts += payout.get('amount_money', {}).get('amount', 0)

            cursor = data.get('cursor')
            if cursor:
                params['cursor'] = cursor
            else:
                break

        available_balance = (total_net_credits - total_payouts) / 100.0

        response = jsonify({'status': 'success', 'balance': available_balance})
        response.headers.add('Access-Control-Allow-Origin', 'http://localhost:8000')
        response.headers.add('Access-Control-Allow-Credentials', 'true')
        return response

    except requests.exceptions.HTTPError as e:
        app.logger.error(f"Square HTTP error: {e.response.text}")
        response = jsonify({'status': 'error', 'error': f'Square API error: {str(e)}'})
        response.headers.add('Access-Control-Allow-Origin', 'http://localhost:8000')
        response.headers.add('Access-Control-Allow-Credentials', 'true')
        return response, 500
    except Exception as e:
        app.logger.error(f"Unexpected error fetching Square balance: {str(e)}")
        response = jsonify({'status': 'error', 'error': str(e)})
        response.headers.add('Access-Control-Allow-Origin', 'http://localhost:8000')
        response.headers.add('Access-Control-Allow-Credentials', 'true')
        return response, 500

        
import json
import plaid
from plaid.exceptions import ApiException

@app.route('/api/accounting/external/plaid/balance', methods=['GET'])
@login_required
@role_required(['admin'])
def get_plaid_balance():
    source = request.args.get('source', 'fnbo')
    conn = get_db()
    cursor = conn.cursor()
    if source == 'paypal':
        cursor.execute("SELECT config_value FROM app_config WHERE config_key = 'plaid_paypal_access_token'")
    else:
        cursor.execute("SELECT config_value FROM app_config WHERE config_key = 'plaid_access_token'")
    row = cursor.fetchone()
    conn.close()
    
    if not row or not row['config_value']:
        return jsonify({
            'status': 'error',
            'error': f'{source.capitalize()} not connected via Plaid',
            'error_code': 'NO_TOKEN'
        }), 400

    access_token = row['config_value']
    
    try:
        client = get_plaid_client()
        plaid_request = plaid.model.accounts_balance_get_request.AccountsBalanceGetRequest(access_token=access_token)
        response = client.accounts_balance_get(plaid_request)
        accounts = response['accounts']
        total_balance = sum(acc.get('balances', {}).get('current', 0) for acc in accounts)
        return jsonify({'status': 'success', 'balance': total_balance})
    
    except ApiException as e:
        try:
            error_body = json.loads(e.body) if e.body else {}
        except:
            error_body = {}
        
        error_code = error_body.get('error_code', 'UNKNOWN')
        error_type = error_body.get('error_type', 'UNKNOWN')
        error_message = error_body.get('error_message', str(e))
        
        resp = jsonify({
            'status': 'error',
            'error': error_message,
            'error_code': error_code,
            'error_type': error_type,
            'plaid_error': error_body
        })
        resp.status_code = 400
        resp.headers['Access-Control-Allow-Origin'] = 'http://localhost:8000'
        resp.headers['Access-Control-Allow-Credentials'] = 'true'
        return resp
    
    except Exception as e:
        return jsonify({
            'status': 'error',
            'error': str(e),
            'error_code': 'SERVER_ERROR'
        }), 500

# ==================== GENRES ====================
 
@app.route('/api/formats', methods=['GET'])
def get_formats():
    """Get all formats"""
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT id, name, created_at FROM formats ORDER BY name')
    formats = cursor.fetchall()
    conn.close()
    return jsonify({'status': 'success', 'formats': [dict(f) for f in formats]})

@app.route('/api/formats', methods=['POST'])
@login_required
@role_required(['admin'])
def create_format():
    """Create a new format"""
    data = request.json
    name = data.get('name', '').strip()
    if not name:
        return jsonify({'status': 'error', 'error': 'Name is required'}), 400
    
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute('INSERT INTO formats (name) VALUES (?)', (name,))
        format_id = cursor.lastrowid
        conn.commit()
        conn.close()
        return jsonify({'status': 'success', 'id': format_id, 'name': name})
    except sqlite3.IntegrityError:
        conn.close()
        return jsonify({'status': 'error', 'error': 'Format already exists'}), 400

@app.route('/api/formats/<int:format_id>', methods=['PUT'])
@login_required
@role_required(['admin'])
def update_format(format_id):
    """Update a format name"""
    data = request.json
    name = data.get('name', '').strip()
    if not name:
        return jsonify({'status': 'error', 'error': 'Name is required'}), 400
    
    conn = get_db()
    cursor = conn.cursor()
    
    cursor.execute('SELECT id FROM records WHERE format_id = ?', (format_id,))
    if cursor.fetchone():
        conn.close()
        return jsonify({'status': 'error', 'error': 'Format is in use by records and cannot be renamed'}), 400
    
    try:
        cursor.execute('UPDATE formats SET name = ? WHERE id = ?', (name, format_id))
        conn.commit()
        conn.close()
        return jsonify({'status': 'success', 'message': 'Format updated'})
    except sqlite3.IntegrityError:
        conn.close()
        return jsonify({'status': 'error', 'error': 'Format name already exists'}), 400

@app.route('/api/formats/<int:format_id>', methods=['DELETE'])
@login_required
@role_required(['admin'])
def delete_format(format_id):
    """Delete a format"""
    conn = get_db()
    cursor = conn.cursor()
    
    cursor.execute('SELECT id FROM records WHERE format_id = ?', (format_id,))
    if cursor.fetchone():
        conn.close()
        return jsonify({'status': 'error', 'error': 'Format is in use by records and cannot be deleted'}), 400
    
    cursor.execute('DELETE FROM formats WHERE id = ?', (format_id,))
    conn.commit()
    conn.close()
    return jsonify({'status': 'success', 'message': 'Format deleted'})

# ==================== AREAS ====================

@app.route('/api/areas', methods=['GET'])
@login_required
@role_required(['admin'])
def get_areas():
    """Get all areas"""
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT id, name, created_at FROM areas ORDER BY name')
    areas = cursor.fetchall()
    conn.close()
    return jsonify({'status': 'success', 'areas': [dict(a) for a in areas]})


@app.route('/api/scan/apply-location', methods=['POST'])
@login_required
@role_required(['admin'])
def apply_scan_location():
    """
    Apply location to multiple records at once.
    """
    data = request.json
    record_ids = data.get('record_ids', [])
    location_id = data.get('location_id')
    location_index_start = data.get('location_index_start', 1)
    
    if not record_ids:
        return jsonify({'status': 'error', 'error': 'record_ids required'}), 400
    
    if not location_id:
        return jsonify({'status': 'error', 'error': 'location_id required'}), 400
    
    conn = get_db()
    cursor = conn.cursor()
    
    cursor.execute('SELECT id FROM locations WHERE id = ?', (location_id,))
    if not cursor.fetchone():
        conn.close()
        return jsonify({'status': 'error', 'error': 'Invalid location_id'}), 400
    
    today = datetime.now().strftime('%Y-%m-%d')
    updated_count = 0
    
    for i, record_id in enumerate(record_ids):
        location_index = location_index_start + i
        cursor.execute('''
            UPDATE records 
            SET location_id = ?,
                location_index = ?,
                last_seen = ?
            WHERE id = ?
        ''', (location_id, location_index, today, record_id))
        updated_count += cursor.rowcount
    
    conn.commit()
    conn.close()
    
    return jsonify({
        'status': 'success',
        'message': f'Updated {updated_count} records',
        'updated_count': updated_count
    })

# ==================== ACCOUNTING: GROSS SALES BY QUARTER ====================

@app.route('/api/accounting/gross-sales-by-period', methods=['GET'])
@login_required
@role_required(['admin'])
def gross_sales_by_period():
    """
    Return gross sales broken out by revenue account for a date range.

    Revenue accounts:
        4000 - Sales Revenue - Square   (card / POS)
        4001 - Sales Revenue - Cash     (register)
        4003 - Sales Revenue - PayPal   (internet)
        4090 - Sales Returns            (subtracted from gross)

    Query params:
        start  YYYY-MM-DD (inclusive)   required
        end    YYYY-MM-DD (inclusive)   required

    Response:
        {
          "status": "success",
          "start": "YYYY-MM-DD",
          "end": "YYYY-MM-DD",
          "square":  { "account_id", "code", "name", "gross" },
          "cash":    { ... },
          "paypal":  { ... },
          "returns": { ... },
          "net_gross": float,
          "entry_count": int
        }

    Each "gross" is credit - debit on that account within the range.
    Returns are typically debit-normal, so a positive "returns.gross"
    means returns were made and should be subtracted from net_gross.
    """
    try:
        start = request.args.get('start')
        end = request.args.get('end')

        if not start or not end:
            return jsonify({'status': 'error', 'error': 'start and end are required'}), 400

        # Validate dates
        try:
            datetime.strptime(start, '%Y-%m-%d')
            datetime.strptime(end, '%Y-%m-%d')
        except ValueError:
            return jsonify({'status': 'error', 'error': 'start and end must be YYYY-MM-DD'}), 400

        if start > end:
            return jsonify({'status': 'error', 'error': 'start must be <= end'}), 400

        conn = get_db()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT
                a.id   AS account_id,
                a.code,
                a.name,
                COALESCE(SUM(jl.credit_amount), 0) AS total_credit_cents,
                COALESCE(SUM(jl.debit_amount), 0)  AS total_debit_cents
            FROM journal_lines jl
            JOIN journal_entries je ON je.id = jl.journal_entry_id
            JOIN accounts a ON a.id = jl.account_id
            WHERE a.code IN ('4000', '4001', '4003', '4090')
              AND date(je.transaction_date) >= date(?)
              AND date(je.transaction_date) <= date(?)
            GROUP BY a.id, a.code, a.name
        ''', (start, end))

        rows = cursor.fetchall()

        # Count of distinct journal entries touching those accounts in range
        cursor.execute('''
            SELECT COUNT(DISTINCT je.id) AS n
            FROM journal_entries je
            JOIN journal_lines jl ON jl.journal_entry_id = je.id
            JOIN accounts a ON a.id = jl.account_id
            WHERE a.code IN ('4000', '4001', '4003', '4090')
              AND date(je.transaction_date) >= date(?)
              AND date(je.transaction_date) <= date(?)
        ''', (start, end))
        entry_count = cursor.fetchone()['n'] or 0

        conn.close()

        by_code = {}
        for row in rows:
            gross_cents = (row['total_credit_cents'] or 0) - (row['total_debit_cents'] or 0)
            by_code[row['code']] = {
                'account_id': row['account_id'],
                'code': row['code'],
                'name': row['name'],
                'gross': gross_cents / 100.0
            }

        # Fill in zeros for any missing accounts so the client always has all keys
        zero_defaults = {
            '4000': 'Sales Revenue - Square',
            '4001': 'Sales Revenue - Cash',
            '4003': 'Sales Revenue - PayPal',
            '4090': 'Sales Returns',
        }
        for code, default_name in zero_defaults.items():
            if code not in by_code:
                by_code[code] = {
                    'account_id': None,
                    'code': code,
                    'name': default_name,
                    'gross': 0.0
                }

        square  = by_code['4000']
        cash    = by_code['4001']
        paypal  = by_code['4003']
        returns = by_code['4090']

        net_gross = round(
            square['gross'] + cash['gross'] + paypal['gross'] - returns['gross'],
            2
        )

        return jsonify({
            'status': 'success',
            'start': start,
            'end': end,
            'square': square,
            'cash': cash,
            'paypal': paypal,
            'returns': returns,
            'net_gross': net_gross,
            'entry_count': entry_count
        })

    except Exception as e:
        app.logger.error(f"Error in gross_sales_by_period: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/records/filter', methods=['GET'])
@login_required
@role_required(['admin'])
def filter_records():
    """
    Filter records by location and date.
    """
    last_seen_after = request.args.get('last_seen_after')
    location_id = request.args.get('location_id', type=int)
    format_id = request.args.get('format_id', type=int)
    status_id = request.args.get('status_id', type=int)
    search = request.args.get('search', '').strip()
    
    conn = get_db()
    cursor = conn.cursor()
    
    query = '''
        SELECT 
            r.*,
            s.status_name,
            cs.condition_name as sleeve_condition_name,
            cd.condition_name as disc_condition_name,
            f.name as format_name,
            l.name as location_name
        FROM records r
        LEFT JOIN d_status s ON r.status_id = s.id
        LEFT JOIN d_condition cs ON r.condition_sleeve_id = cs.id
        LEFT JOIN d_condition cd ON r.condition_disc_id = cd.id
        LEFT JOIN formats f ON r.format_id = f.id
        LEFT JOIN locations l ON r.location_id = l.id
        WHERE 1=1
    '''
    params = []
    
    if last_seen_after:
        query += ' AND date(r.last_seen) >= date(?)'
        params.append(last_seen_after)
    
    if location_id:
        query += ' AND r.location_id = ?'
        params.append(location_id)
    
    if format_id:
        query += ' AND r.format_id = ?'
        params.append(format_id)
    
    if status_id:
        query += ' AND r.status_id = ?'
        params.append(status_id)
    
    if search:
        query += ' AND (r.artist LIKE ? OR r.title LIKE ? OR r.barcode LIKE ? OR r.catalog_number LIKE ?)'
        search_term = f'%{search}%'
        params.extend([search_term, search_term, search_term, search_term])
    
    query += ' ORDER BY r.last_seen DESC, r.created_at DESC'
    
    cursor.execute(query, params)
    records = cursor.fetchall()
    conn.close()
    
    return jsonify({
        'status': 'success',
        'records': [dict(r) for r in records],
        'count': len(records)
    })

@app.route('/api/gift-card/adjust', methods=['POST'])
@login_required
def gift_card_adjust():
    """
    Add or remove credit on a gift card. Activates the card if it doesn't exist.
    Every write is a journal_entries_simple row (source_type='gift_card').
    If `reference_id` is provided and an entry already exists for it, the
    previous result is returned unchanged (idempotent retry).
    """
    try:
        data = request.json or {}
        code = (data.get('code') or '').upper().strip()
        reason = (data.get('reason') or '').strip()
        reference_id = (data.get('reference_id') or '').strip()

        if not code:
            return jsonify({'status': 'error', 'error': 'code is required'}), 400

        try:
            delta = float(data.get('delta', 0))
        except (TypeError, ValueError):
            return jsonify({'status': 'error', 'error': 'delta must be a number'}), 400

        if delta == 0:
            return jsonify({'status': 'error', 'error': 'delta cannot be zero'}), 400

        conn = get_db()
        cursor = conn.cursor()

        # Idempotency: return prior result for a reused reference_id
        if reference_id:
            cursor.execute('''
                SELECT id, source_id, amount, description
                FROM journal_entries_simple
                WHERE source_type = 'gift_card' AND reference_id = ?
                LIMIT 1
            ''', (reference_id,))
            prior = cursor.fetchone()
            if prior:
                cursor.execute('''
                    SELECT COALESCE(SUM(amount), 0) AS balance
                    FROM journal_entries_simple
                    WHERE source_id = ? AND source_type IN ('gift_card', 'gift_card_redeem')
                ''', (prior['source_id'],))
                bal = float(cursor.fetchone()['balance']) / 100.0
                conn.close()
                return jsonify({
                    'status': 'success',
                    'message': 'Already processed (idempotent replay)',
                    'code': prior['source_id'],
                    'is_new_card': False,
                    'delta': float(prior['amount']) / 100.0,
                    'previous_balance': bal - float(prior['amount']) / 100.0,
                    'new_balance': bal,
                    'entry_id': prior['id'],
                    'idempotent_replay': True
                })

        cursor.execute('''
            SELECT id, description FROM journal_entries_simple
            WHERE source_type = 'gift_card' AND source_id = ? LIMIT 1
        ''', (code,))
        existing = cursor.fetchone()
        is_new_card = existing is None

        cursor.execute('''
            SELECT COALESCE(SUM(amount), 0) AS balance
            FROM journal_entries_simple
            WHERE source_id = ? AND source_type IN ('gift_card', 'gift_card_redeem')
        ''', (code,))
        current_balance = float(cursor.fetchone()['balance']) / 100.0

        new_balance = current_balance + delta
        if new_balance < 0:
            conn.close()
            return jsonify({'status': 'error',
                            'error': f'Cannot remove ${abs(delta):.2f}. Card balance is only ${current_balance:.2f}.'}), 400

        cursor.execute("SELECT id FROM accounts WHERE code = '2015'")
        liability = cursor.fetchone()
        cursor.execute("SELECT id FROM accounts WHERE code = '1015'")
        cash = cursor.fetchone()
        if not liability or not cash:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Gift card accounts not found'}), 500

        today = datetime.now().strftime('%Y-%m-%d')
        amount_cents = int(round(abs(delta) * 100))
        signed_amount = amount_cents if delta > 0 else -amount_cents

        if is_new_card:
            description = f"{code} | ${delta:.2f} | NEW GIFT CARD"
            if reason: description += f" | {reason}"
            post_from_id, post_to_id = cash['id'], liability['id']
        else:
            direction = 'ADD' if delta > 0 else 'REMOVE'
            description = f"{code} | {direction} | ${abs(delta):.2f}"
            if reason: description += f" | {reason}"
            if delta > 0:
                post_from_id, post_to_id = cash['id'], liability['id']
            else:
                post_from_id, post_to_id = liability['id'], cash['id']

        try:
            cursor.execute('''
                INSERT INTO journal_entries_simple (
                    transaction_date, description, source_type, source_id,
                    post_from, post_to, amount, reference_id, created_at
                ) VALUES (?, ?, 'gift_card', ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ''', (today, description, code, post_from_id, post_to_id,
                  signed_amount, reference_id or None))
        except sqlite3.IntegrityError:
            conn.rollback()
            conn.close()
            return jsonify({'status': 'success',
                            'message': 'Already processed (idempotent replay)',
                            'code': code, 'idempotent_replay': True}), 200

        entry_id = cursor.lastrowid
        conn.commit()
        conn.close()

        return jsonify({
            'status': 'success',
            'message': (f'Activated card {code} with ${delta:.2f}' if is_new_card
                        else f'{"Added" if delta > 0 else "Removed"} ${abs(delta):.2f}'),
            'code': code, 'is_new_card': is_new_card, 'delta': delta,
            'previous_balance': current_balance, 'new_balance': new_balance,
            'entry_id': entry_id
        })

    except Exception as e:
        app.logger.error(f'Gift card adjust error: {str(e)}')
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/gift-card/balance/<code>', methods=['GET'])
def get_gift_card_balance(code):
    """Get current balance for a gift card from journal_entries_simple"""
    try:
        code = code.upper().strip()
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT id, source_id, description 
            FROM journal_entries_simple 
            WHERE source_type = 'gift_card' AND source_id = ?
        ''', (code,))
        entry = cursor.fetchone()
        
        if not entry:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Gift card not found'}), 404
        
        cursor.execute('''
            SELECT COALESCE(SUM(amount), 0) as balance
            FROM journal_entries_simple
            WHERE source_id = ? 
              AND source_type IN ('gift_card', 'gift_card_redeem')
        ''', (code,))
        
        result = cursor.fetchone()
        conn.close()
        
        balance = float(result['balance']) / 100.0 if result else 0
        
        description = entry['description'] or ''
        recipient = 'Unknown'
        if ' | ' in description:
            parts = description.split(' | ')
            if len(parts) > 0:
                recipient = parts[0]
        
        return jsonify({
            'status': 'success',
            'code': code,
            'balance': balance,
            'recipient': recipient,
            'description': description
        })
        
    except Exception as e:
        app.logger.error(f"Error getting gift card balance: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500
 
@app.route('/api/gift-card/redeem', methods=['POST'])
@login_required
def redeem_gift_card():
    """Redeem a gift card at checkout using journal_entries_simple"""
    try:
        data = request.json
        
        code = data.get('code', '').upper().strip()
        purchase_amount = float(data.get('purchase_amount', 0))
        order_id = data.get('order_id', '')
        
        if not code:
            return jsonify({'status': 'error', 'error': 'Code is required'}), 400
        
        if purchase_amount <= 0:
            return jsonify({'status': 'error', 'error': 'Purchase amount must be greater than 0'}), 400
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT id, source_id, description 
            FROM journal_entries_simple 
            WHERE source_type = 'gift_card' AND source_id = ?
        ''', (code,))
        entry = cursor.fetchone()
        
        if not entry:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Gift card not found'}), 404
        
        cursor.execute('''
            SELECT COALESCE(SUM(amount), 0) as balance
            FROM journal_entries_simple
            WHERE source_id = ? 
              AND source_type IN ('gift_card', 'gift_card_redeem')
        ''', (code,))
        
        result = cursor.fetchone()
        balance = float(result['balance']) / 100.0 if result else 0
        
        if balance <= 0:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Gift card has no balance'}), 400
        
        apply_amount = min(balance, purchase_amount)
        apply_amount_cents = int(round(apply_amount * 100))
        
        cursor.execute('SELECT id FROM accounts WHERE code = ?', ('4000',))
        revenue = cursor.fetchone()
        if not revenue:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Revenue account (4000) not found'}), 500
        
        cursor.execute('SELECT id FROM accounts WHERE code = ?', ('2015',))
        liability = cursor.fetchone()
        if not liability:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Store Credit Liability account (2015) not found'}), 500
        
        today = datetime.now().strftime('%Y-%m-%d')
        description = f"{code} | REDEEM | ${apply_amount:.2f}"
        if order_id:
            description += f" | Order #{order_id}"
        
        cursor.execute('''
            INSERT INTO journal_entries_simple (
                transaction_date, 
                description, 
                source_type, 
                source_id, 
                post_from, 
                post_to, 
                amount,
                created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        ''', (
            today, 
            description, 
            'gift_card_redeem', 
            code, 
            liability['id'],
            revenue['id'],
            -apply_amount_cents
        ))
        
        entry_id = cursor.lastrowid
        
        conn.commit()
        
        cursor.execute('''
            SELECT COALESCE(SUM(amount), 0) as balance
            FROM journal_entries_simple
            WHERE source_id = ? 
              AND source_type IN ('gift_card', 'gift_card_redeem')
        ''', (code,))
        
        result = cursor.fetchone()
        new_balance = float(result['balance']) / 100.0 if result else 0
        
        conn.close()
        
        return jsonify({
            'status': 'success',
            'message': f'${apply_amount:.2f} applied from gift card',
            'code': code,
            'applied_amount': apply_amount,
            'new_balance': new_balance,
            'remaining_purchase_amount': purchase_amount - apply_amount,
            'entry_id': entry_id
        })
        
    except Exception as e:
        app.logger.error(f"Error redeeming gift card: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/gift-card/print', methods=['POST'])
@login_required
@role_required(['admin'])
def print_gift_card_barcodes():
    """Generate barcodes for printing - NO database records created"""
    try:
        data = request.json
        count = int(data.get('count', 10))
        
        if count < 1 or count > 100:
            return jsonify({'status': 'error', 'error': 'Count must be between 1 and 100'}), 400
        
        import random
        import string
        
        codes = []
        for _ in range(count):
            while True:
                random_part = ''.join(random.choices(string.ascii_uppercase + string.digits, k=8))
                code = f"GC-{random_part}"
                
                conn = get_db()
                cursor = conn.cursor()
                cursor.execute('SELECT id FROM journal_entries WHERE source_type = "gift_card" AND source_id = ?', (code,))
                exists = cursor.fetchone()
                conn.close()
                
                if not exists:
                    codes.append(code)
                    break
        
        return jsonify({
            'status': 'success',
            'codes': codes,
            'count': len(codes)
        })
        
    except Exception as e:
        app.logger.error(f"Error printing barcodes: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/gift-card/list', methods=['GET'])
@login_required
@role_required(['admin'])
def list_gift_cards():
    """List all gift cards with their current balances from journal_entries_simple"""
    try:
        search = request.args.get('search', '').strip()
        
        conn = get_db()
        cursor = conn.cursor()
        
        query = '''
            SELECT DISTINCT 
                jes.source_id as code,
                jes.description,
                MIN(jes.transaction_date) as created_at,
                MAX(jes.id) as entry_id
            FROM journal_entries_simple jes
            WHERE jes.source_type = 'gift_card'
        '''
        params = []
        
        if search:
            query += ' AND (jes.source_id LIKE ? OR jes.description LIKE ?)'
            search_term = f'%{search.upper()}%'
            params.extend([search_term, search_term])
        
        query += ' GROUP BY jes.source_id, jes.description ORDER BY created_at DESC'
        
        cursor.execute(query, params)
        entries = cursor.fetchall()
        
        result = []
        for entry in entries:
            code = entry['code']
            
            cursor.execute('''
                SELECT COALESCE(SUM(amount), 0) as balance
                FROM journal_entries_simple
                WHERE source_id = ? 
                  AND source_type IN ('gift_card', 'gift_card_redeem')
            ''', (code,))
            
            balance_result = cursor.fetchone()
            balance = float(balance_result['balance']) / 100.0 if balance_result else 0
            
            description = entry['description'] or ''
            recipient = 'Unknown'
            card_value = 0
            record_info = ''
            
            if ' | ' in description:
                parts = description.split(' | ')
                if len(parts) > 0:
                    recipient = parts[0]
                if len(parts) > 2:
                    value_part = parts[2] if len(parts) > 2 else ''
                    if value_part.startswith('$'):
                        try:
                            card_value = float(value_part.replace('$', ''))
                        except:
                            pass
                if len(parts) > 3:
                    record_info = parts[3] if len(parts) > 3 else ''
            
            cursor.execute('''
                SELECT transaction_date 
                FROM journal_entries_simple 
                WHERE source_type = 'gift_card_redeem' 
                  AND source_id = ?
                ORDER BY transaction_date DESC 
                LIMIT 1
            ''', (code,))
            last_used = cursor.fetchone()
            
            result.append({
                'code': code,
                'recipient_name': recipient,
                'balance': balance,
                'card_value': card_value,
                'record_info': record_info,
                'created_at': entry['created_at'],
                'last_used': last_used['transaction_date'] if last_used else None,
                'entry_id': entry['entry_id']
            })
        
        show_empty = request.args.get('show_empty', 'true').lower() == 'true'
        if not show_empty:
            result = [r for r in result if r['balance'] > 0]
        
        conn.close()
        
        return jsonify({
            'status': 'success',
            'gift_cards': result,
            'count': len(result)
        })
        
    except Exception as e:
        app.logger.error(f"Error listing gift cards: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


# ==================== FEEDBACK NOTIFICATION ENDPOINTS ====================

@app.route('/api/feedback/unread-count', methods=['GET'])
@login_required
@role_required(['admin'])
def get_unread_feedback_count():
    """Get count of unread feedback (notified = 0)"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT COUNT(*) as count 
            FROM feedback 
            WHERE notified = 0 OR notified IS NULL
        ''')
        
        result = cursor.fetchone()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'count': result['count'] if result else 0
        })
        
    except Exception as e:
        app.logger.error(f"Error getting unread feedback count: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/feedback/unread', methods=['GET'])
@login_required
@role_required(['admin'])
def get_unread_feedback():
    """Get all unread feedback (notified = 0)"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT 
                id,
                type_of_feedback,
                content,
                contact_info,
                event_name,
                status,
                notified,
                created_at
            FROM feedback
            WHERE notified = 0 OR notified IS NULL
            ORDER BY created_at DESC
            LIMIT 50
        ''')
        
        rows = cursor.fetchall()
        conn.close()
        
        feedback_list = []
        for row in rows:
            feedback_list.append({
                'id': row['id'],
                'type_of_feedback': row['type_of_feedback'],
                'content': row['content'],
                'contact_info': row['contact_info'],
                'event_name': row['event_name'],
                'status': row['status'],
                'notified': bool(row['notified']) if row['notified'] is not None else False,
                'created_at': row['created_at'],
                'email': row['contact_info'] or 'Anonymous'
            })
        
        return jsonify({
            'status': 'success',
            'notifications': feedback_list,
            'count': len(feedback_list)
        })
        
    except Exception as e:
        app.logger.error(f"Error getting unread feedback: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/feedback/<int:feedback_id>/mark-read', methods=['POST'])
@login_required
@role_required(['admin'])
def mark_feedback_read(feedback_id):
    """Mark feedback as read (set notified = 1)"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            UPDATE feedback 
            SET notified = 1 
            WHERE id = ?
        ''', (feedback_id,))
        
        if cursor.rowcount == 0:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Feedback not found'}), 404
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'message': f'Feedback #{feedback_id} marked as read'
        })
        
    except Exception as e:
        app.logger.error(f"Error marking feedback read: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500
 


@app.route('/api/orders/<int:order_id>', methods=['GET'])
@login_required
@role_required(['admin'])
def get_order_details(order_id):
    """Get detailed information for a specific order including items"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT 
                id,
                order_number,
                customer_name,
                customer_email,
                customer_phone,
                shipping_address,
                notes,
                status,
                notified,
                created_at,
                updated_at
            FROM record_orders
            WHERE id = ?
        ''', (order_id,))
        
        order = cursor.fetchone()
        
        if not order:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Order not found'}), 404
        
        cursor.execute('''
            SELECT 
                oi.id,
                oi.record_id,
                oi.quantity,
                oi.price_at_time,
                r.artist,
                r.title,
                r.barcode,
                r.image_url
            FROM order_items oi
            LEFT JOIN records r ON oi.record_id = r.id
            WHERE oi.order_id = ?
        ''', (order_id,))
        
        items = cursor.fetchall()
        conn.close()
        
        items_list = []
        for item in items:
            items_list.append({
                'id': item['id'],
                'record_id': item['record_id'],
                'quantity': item['quantity'],
                'price_at_time': float(item['price_at_time']) if item['price_at_time'] else 0,
                'artist': item['artist'],
                'title': item['title'],
                'barcode': item['barcode'],
                'image_url': item['image_url']
            })
        
        return jsonify({
            'status': 'success',
            'order': {
                'id': order['id'],
                'order_number': order['order_number'],
                'customer_name': order['customer_name'],
                'customer_email': order['customer_email'],
                'customer_phone': order['customer_phone'],
                'shipping_address': order['shipping_address'],
                'notes': order['notes'],
                'status': order['status'],
                'notified': bool(order['notified']) if order['notified'] is not None else False,
                'created_at': order['created_at'],
                'updated_at': order['updated_at'],
                'items': items_list,
                'item_count': len(items_list)
            }
        })
        
    except Exception as e:
        app.logger.error(f"Error getting order details: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/orders', methods=['POST'])
def create_order():
    """Create a new order (public endpoint)"""
    try:
        data = request.json
        
        required_fields = ['customer_name']
        for field in required_fields:
            if field not in data or not data[field]:
                return jsonify({'status': 'error', 'error': f'{field} is required'}), 400
        
        customer_name = data['customer_name'].strip()
        customer_email = data.get('customer_email', '').strip()
        customer_phone = data.get('customer_phone', '').strip()
        shipping_address = data.get('shipping_address', '').strip()
        notes = data.get('notes', '').strip()
        items = data.get('items', [])
        
        if not items or len(items) == 0:
            return jsonify({'status': 'error', 'error': 'At least one item is required'}), 400
        
        date_str = datetime.now().strftime('%Y%m%d')
        random_chars = ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
        order_number = f"ORD-{date_str}-{random_chars}"
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('BEGIN TRANSACTION')
        
        cursor.execute('''
            INSERT INTO record_orders (
                order_number,
                customer_name,
                customer_email,
                customer_phone,
                shipping_address,
                notes,
                status,
                notified,
                created_at,
                updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'pending', 0, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
        ''', (order_number, customer_name, customer_email, customer_phone, shipping_address, notes))
        
        order_id = cursor.lastrowid
        
        total_amount = 0
        for item in items:
            record_id = item.get('record_id')
            quantity = item.get('quantity', 1)
            price_at_time = item.get('price_at_time', 0)
            
            if not record_id:
                conn.rollback()
                conn.close()
                return jsonify({'status': 'error', 'error': 'record_id is required for each item'}), 400
            
            if not price_at_time:
                cursor.execute('SELECT store_price FROM records WHERE id = ?', (record_id,))
                record = cursor.fetchone()
                if record:
                    price_at_time = record['store_price']
                else:
                    conn.rollback()
                    conn.close()
                    return jsonify({'status': 'error', 'error': f'Record #{record_id} not found'}), 404
            
            cursor.execute('''
                INSERT INTO order_items (order_id, record_id, quantity, price_at_time)
                VALUES (?, ?, ?, ?)
            ''', (order_id, record_id, quantity, price_at_time))
            
            total_amount += price_at_time * quantity
        
        conn.commit()
        conn.close()
        
        try:
            admin_conn = get_db()
            admin_cursor = admin_conn.cursor()
            admin_cursor.execute('SELECT email FROM users WHERE role = "admin" AND email IS NOT NULL')
            admins = admin_cursor.fetchall()
            admin_conn.close()
            
            for admin in admins:
                subject = f"🛒 New Order Received - {order_number}"
                body = f"""
New order received!

Order Number: {order_number}
Customer: {customer_name}
Email: {customer_email or 'Not provided'}
Phone: {customer_phone or 'Not provided'}

Items:
"""
                for item in items:
                    body += f"  - Record #{item.get('record_id')} x {item.get('quantity', 1)} @ ${item.get('price_at_time', 0):.2f}\n"
                
                body += f"""
Total: ${total_amount:.2f}
Shipping Address: {shipping_address or 'Not provided'}
Notes: {notes or 'None'}

View in Admin Panel: https://www.pigstylemusic.com/admin#record-orders
                """
                send_email(admin['email'], subject, body, from_name="PigStyle Music Orders")
        except Exception as e:
            app.logger.error(f"Error sending order notification email: {str(e)}")
        
        return jsonify({
            'status': 'success',
            'message': 'Order created successfully',
            'order_id': order_id,
            'order_number': order_number,
            'total_amount': total_amount
        }), 201
        
    except Exception as e:
        app.logger.error(f"Error creating order: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

  

 


# ==================== ORDER NOTIFICATION HELPER ====================

def send_order_notification(email, artist, title, action='new'):
    """Send admin notification for new order request."""
    try:
        admin_conn = get_db()
        admin_cursor = admin_conn.cursor()
        admin_cursor.execute('SELECT email FROM users WHERE role = "admin" AND email IS NOT NULL')
        admins = admin_cursor.fetchall()
        admin_conn.close()
        
        for admin in admins:
            subject = f"📦 New Order Request: {artist} - {title}"
            body = f"""
New order request!

Email: {email}
Artist: {artist}
Title: {title}
Action: {action}

View in Admin Panel:
https://www.pigstylemusic.com/admin#record-orders
            """
            send_email(admin['email'], subject, body, from_name="PigStyle Music Orders")
    except Exception as e:
        app.logger.error(f"Error sending order notification email: {str(e)}")

def send_order_notification_dup(email, artist, title, action='new'):
    """Send admin notification for new order request."""
    try:
        admin_conn = get_db()
        admin_cursor = admin_conn.cursor()
        admin_cursor.execute('SELECT email FROM users WHERE role = "admin" AND email IS NOT NULL')
        admins = admin_cursor.fetchall()
        admin_conn.close()
        
        for admin in admins:
            subject = f"📦 New Order Request: {artist} - {title}"
            body = f"""
New order request!

Email: {email}
Artist: {artist}
Title: {title}
Action: {action}

View in Admin Panel:
https://www.pigstylemusic.com/admin#email-subscriptions
            """
            send_email(admin['email'], subject, body, from_name="PigStyle Music Orders")
    except Exception as e:
        app.logger.error(f"Error sending order notification email: {str(e)}")


# ==================== SUBSCRIPTION ENDPOINT (NO EMAIL) ====================

@app.route('/api/subscribe', methods=['POST'])
def subscribe():
    """Subscribe a user to email notifications for specific artists/titles"""
    try:
        data = request.get_json()
        
        if not data:
            return jsonify({'status': 'error', 'error': 'No data provided'}), 400
        
        email = data.get('email', '').strip().lower() if data.get('email') else ''
        artist = data.get('artist', '').strip() if data.get('artist') else ''
        title = data.get('title', '').strip() if data.get('title') else ''
        
        if not email or '@' not in email or '.' not in email:
            return jsonify({'status': 'error', 'error': 'Valid email address required'}), 400
        
        if not artist:
            return jsonify({'status': 'error', 'error': 'Artist name is required'}), 400
        
        title_value = title if title else None
        
        conn = get_db()
        cursor = conn.cursor()
        
        if title_value:
            cursor.execute('''
                SELECT id, is_active, notified 
                FROM email_subscriptions 
                WHERE email = ? AND artist = ? AND title = ?
            ''', (email, artist, title_value))
        else:
            cursor.execute('''
                SELECT id, is_active, notified 
                FROM email_subscriptions 
                WHERE email = ? AND artist = ? AND (title IS NULL OR title = '')
            ''', (email, artist))
        
        existing = cursor.fetchone()
        
        if existing:
            if not existing['is_active']:
                cursor.execute('''
                    UPDATE email_subscriptions 
                    SET is_active = 1, notified = 0, updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                ''', (existing['id'],))
                conn.commit()
                conn.close()
                return jsonify({
                    'status': 'success',
                    'message': 'Subscription reactivated',
                    'already_subscribed': False,
                    'subscription_id': existing['id']
                }), 200
            
            if existing['notified'] == 1:
                cursor.execute('''
                    UPDATE email_subscriptions 
                    SET notified = 0, updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                ''', (existing['id'],))
                conn.commit()
                conn.close()
                return jsonify({
                    'status': 'success',
                    'message': 'Subscription re-notified',
                    'already_subscribed': False,
                    'subscription_id': existing['id']
                }), 200
            
            conn.close()
            return jsonify({
                'status': 'success',
                'message': 'You are already subscribed to these notifications',
                'already_subscribed': True,
                'subscription_id': existing['id']
            }), 200
        
        cursor.execute('''
            INSERT INTO email_subscriptions (
                email, 
                artist, 
                title, 
                is_active, 
                notified,
                created_at
            ) VALUES (?, ?, ?, 1, 0, CURRENT_TIMESTAMP)
        ''', (email, artist, title_value))
        
        subscription_id = cursor.lastrowid
        conn.commit()
        conn.close()
        
        app.logger.info(f"New subscription: {email} - Artist: {artist}, Title: {title_value or 'Any'}")
        
        return jsonify({
            'status': 'success',
            'message': 'Subscription created successfully',
            'subscription_id': subscription_id
        }), 201
        
    except Exception as e:
        app.logger.error(f"Error creating subscription: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500


# ==================== RECORD ORDERS ENDPOINT (NO EMAIL) ====================
@app.route('/api/record-orders', methods=['POST'])
def create_record_order():
    """
    Create a new record order request.
    Uses the separate record_orders table.
    Accepts EITHER an email OR a phone number as contact info.
    Optionally accepts a format (e.g. Vinyl, CD, Cassette).
    """
    try:
        data = request.get_json()
        
        if not data:
            return jsonify({'status': 'error', 'error': 'No data provided'}), 400
        
        contact = data.get('contact', '').strip() if data.get('contact') else ''
        artist = data.get('artist', '').strip() if data.get('artist') else ''
        title = data.get('title', '').strip() if data.get('title') else ''
        format_value = data.get('format', '').strip() if data.get('format') else None
        
        # Fallback: accept legacy 'email' key for backwards compatibility
        if not contact and data.get('email'):
            contact = data.get('email', '').strip().lower()
        
        if not contact:
            return jsonify({'status': 'error', 'error': 'Email or phone number required'}), 400
        
        # Validate contact: either a valid email OR a valid phone number
        is_email = re.match(r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$', contact)
        is_phone = re.match(r'^[\d\s\-\(\)\+\.]{7,}$', contact)
        
        if not is_email and not is_phone:
            return jsonify({'status': 'error', 'error': 'Valid email address or phone number required'}), 400
        
        if not artist:
            return jsonify({'status': 'error', 'error': 'Artist name is required'}), 400
        
        if not title:
            return jsonify({'status': 'error', 'error': 'Record title is required'}), 400
        
        # Normalize email to lowercase if it's an email
        if is_email:
            contact = contact.lower()
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT id, status, notified 
            FROM record_orders 
            WHERE email = ? AND artist = ? AND title = ?
        ''', (contact, artist, title))
        
        existing = cursor.fetchone()
        
        if existing:
            if existing['status'] in ('cancelled', 'completed'):
                cursor.execute('''
                    UPDATE record_orders 
                    SET status = 'pending', notified = 0, updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                ''', (existing['id'],))
                conn.commit()
                conn.close()
                return jsonify({
                    'status': 'success',
                    'message': 'Order request reactivated',
                    'order_id': existing['id'],
                    'already_exists': True
                }), 200
            
            if existing['notified'] == 1:
                cursor.execute('''
                    UPDATE record_orders 
                    SET notified = 0, updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                ''', (existing['id'],))
                conn.commit()
                conn.close()
                return jsonify({
                    'status': 'success',
                    'message': 'Order request re-notified',
                    'order_id': existing['id'],
                    'already_exists': True
                }), 200
            
            conn.close()
            return jsonify({
                'status': 'success',
                'message': 'You already have an order request for this record',
                'order_id': existing['id'],
                'already_exists': True
            }), 200
        
        # Attempt to store format if the column exists; otherwise ignore gracefully
        try:
            cursor.execute('''
                INSERT INTO record_orders (
                    email, 
                    artist, 
                    title, 
                    format,
                    status,
                    notified,
                    created_at
                ) VALUES (?, ?, ?, ?, 'pending', 0, CURRENT_TIMESTAMP)
            ''', (contact, artist, title, format_value))
        except sqlite3.OperationalError:
            # 'format' column doesn't exist yet — insert without it
            cursor.execute('''
                INSERT INTO record_orders (
                    email, 
                    artist, 
                    title, 
                    status,
                    notified,
                    created_at
                ) VALUES (?, ?, ?, 'pending', 0, CURRENT_TIMESTAMP)
            ''', (contact, artist, title))
        
        order_id = cursor.lastrowid
        conn.commit()
        conn.close()
        
        app.logger.info(f"New order request: {contact} - Artist: {artist}, Title: {title}, Format: {format_value or 'Any'}")
        
        return jsonify({
            'status': 'success',
            'message': 'Order request placed successfully',
            'order_id': order_id
        }), 201
        
    except Exception as e:
        app.logger.error(f"Error creating order request: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/record-orders', methods=['GET'])
@login_required
@role_required(['admin'])
def get_all_orders():
    """Get all record order requests with filtering and pagination"""
    try:
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 50, type=int)
        status = request.args.get('status', 'all')
        search = request.args.get('search', '').strip()

        offset = (page - 1) * per_page

        conn = get_db()
        cursor = conn.cursor()

        # Detect whether the format column exists so the SELECT stays valid
        cursor.execute("PRAGMA table_info(record_orders)")
        columns = {row['name'] for row in cursor.fetchall()}
        has_format = 'format' in columns

        format_select = ", format" if has_format else ", NULL AS format"

        query = f'''
            SELECT
                id,
                email,
                artist,
                title
                {format_select},
                status,
                notified,
                created_at,
                updated_at
            FROM record_orders
            WHERE 1=1
        '''
        params = []

        if status != 'all':
            query += ' AND status = ?'
            params.append(status)

        if search:
            query += ''' AND (
                email LIKE ? OR
                artist LIKE ? OR
                title LIKE ? OR
                status LIKE ?
            )'''
            search_term = f'%{search}%'
            params.extend([search_term, search_term, search_term, search_term])
            if has_format:
                query += ' OR format LIKE ?'
                params.append(search_term)

        query += ' ORDER BY created_at DESC LIMIT ? OFFSET ?'
        params.extend([per_page, offset])

        cursor.execute(query, params)
        rows = cursor.fetchall()

        count_query = 'SELECT COUNT(*) as total FROM record_orders WHERE 1=1'
        count_params = []
        if status != 'all':
            count_query += ' AND status = ?'
            count_params.append(status)
        if search:
            count_query += ''' AND (
                email LIKE ? OR
                artist LIKE ? OR
                title LIKE ? OR
                status LIKE ?
            )'''
            count_params.extend([search_term, search_term, search_term, search_term])
            if has_format:
                count_query += ' OR format LIKE ?'
                count_params.append(search_term)

        cursor.execute(count_query, count_params)
        total = cursor.fetchone()['total']
        conn.close()

        orders_list = []
        for row in rows:
            orders_list.append({
                'id': row['id'],
                'email': row['email'],
                'artist': row['artist'],
                'title': row['title'],
                'format': row['format'],
                'status': row['status'],
                'notified': bool(row['notified']) if row['notified'] is not None else False,
                'created_at': row['created_at'],
                'updated_at': row['updated_at']
            })

        return jsonify({
            'status': 'success',
            'orders': orders_list,
            'total': total,
            'page': page,
            'per_page': per_page,
            'total_pages': (total + per_page - 1) // per_page if total > 0 else 1
        })

    except Exception as e:
        app.logger.error(f"Error getting record orders: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


# ==================== BULK RECORD UPDATE ====================

@app.route('/api/records/bulk-update', methods=['POST'])
@login_required
@role_required(['admin'])
def bulk_update_records():
    """
    Apply one or more field updates to a list of records.

    Body:
        {
          "record_ids": [1, 2, 3],
          "format_id": 2,                  # optional
          "status_id": 2,                  # optional
          "location_id": 17,               # optional
          "clear_location_index": true     # optional, default false
        }

    At least one of format_id / status_id / location_id must be present.
    """
    try:
        data = request.get_json()
        if not data:
            return jsonify({'status': 'error', 'error': 'No data provided'}), 400

        record_ids = data.get('record_ids') or []
        if not isinstance(record_ids, list) or not record_ids:
            return jsonify({'status': 'error', 'error': 'record_ids must be a non-empty list'}), 400

        # Coerce to ints, reject anything invalid
        try:
            record_ids = [int(rid) for rid in record_ids]
        except (TypeError, ValueError):
            return jsonify({'status': 'error', 'error': 'record_ids must be integers'}), 400

        format_id = data.get('format_id')
        status_id = data.get('status_id')
        location_id = data.get('location_id')
        clear_location_index = bool(data.get('clear_location_index', False))

        if format_id is None and status_id is None and location_id is None:
            return jsonify({'status': 'error', 'error': 'At least one of format_id, status_id, location_id is required'}), 400

        conn = get_db()
        cursor = conn.cursor()

        # Validate format_id if present
        if format_id is not None:
            try:
                format_id = int(format_id)
            except (TypeError, ValueError):
                conn.close()
                return jsonify({'status': 'error', 'error': 'format_id must be an integer'}), 400
            cursor.execute('SELECT id FROM formats WHERE id = ?', (format_id,))
            if not cursor.fetchone():
                conn.close()
                return jsonify({'status': 'error', 'error': f'format_id {format_id} not found'}), 400

        # Validate status_id if present
        if status_id is not None:
            try:
                status_id = int(status_id)
            except (TypeError, ValueError):
                conn.close()
                return jsonify({'status': 'error', 'error': 'status_id must be an integer'}), 400
            cursor.execute('SELECT id FROM d_status WHERE id = ?', (status_id,))
            if not cursor.fetchone():
                conn.close()
                return jsonify({'status': 'error', 'error': f'status_id {status_id} not found'}), 400

        # Validate location_id if present
        if location_id is not None:
            try:
                location_id = int(location_id)
            except (TypeError, ValueError):
                conn.close()
                return jsonify({'status': 'error', 'error': 'location_id must be an integer'}), 400
            cursor.execute('SELECT id FROM locations WHERE id = ?', (location_id,))
            if not cursor.fetchone():
                conn.close()
                return jsonify({'status': 'error', 'error': f'location_id {location_id} not found'}), 400

        # Build a single UPDATE so it's atomic across the set
        set_clauses = []
        params = []

        if format_id is not None:
            set_clauses.append('format_id = ?')
            params.append(format_id)

        if status_id is not None:
            set_clauses.append('status_id = ?')
            params.append(status_id)

        if location_id is not None:
            set_clauses.append('location_id = ?')
            params.append(location_id)
            if clear_location_index:
                set_clauses.append('location_index = NULL')
            # A location move counts as a sighting
            set_clauses.append('last_seen = ?')
            params.append(datetime.now().strftime('%Y-%m-%d'))

        placeholders = ','.join('?' for _ in record_ids)
        params.extend(record_ids)

        sql = f'UPDATE records SET {", ".join(set_clauses)} WHERE id IN ({placeholders})'

        cursor.execute('BEGIN TRANSACTION')
        cursor.execute(sql, params)
        updated_count = cursor.rowcount
        conn.commit()
        conn.close()

        app.logger.info(
            f"Bulk update by {session.get('username')}: "
            f"{updated_count} record(s) updated "
            f"(format_id={format_id}, status_id={status_id}, location_id={location_id})"
        )

        return jsonify({
            'status': 'success',
            'updated_count': updated_count,
            'record_ids': record_ids
        })

    except Exception as e:
        app.logger.error(f"Error in bulk_update_records: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/record-orders/<int:order_id>', methods=['PUT'])
@login_required
@role_required(['admin'])
def update_order_status(order_id):
    """Update order status"""
    try:
        data = request.json
        new_status = data.get('status')
        
        if not new_status:
            return jsonify({'status': 'error', 'error': 'Status is required'}), 400
        
          
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            UPDATE record_orders 
            SET status = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        ''', (new_status, order_id))
        
        if cursor.rowcount == 0:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Order not found'}), 404
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'message': f'Order status updated to {new_status}'
        })
        
    except Exception as e:
        app.logger.error(f"Error updating order status: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/record-orders/<int:order_id>', methods=['DELETE'])
@login_required
@role_required(['admin'])
def delete_order(order_id):
    """Delete an order"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('DELETE FROM record_orders WHERE id = ?', (order_id,))
        
        if cursor.rowcount == 0:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Order not found'}), 404
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'message': f'Order #{order_id} deleted successfully'
        })
        
    except Exception as e:
        app.logger.error(f"Error deleting order: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500
 
@app.route('/api/orders/unread', methods=['GET'])
@login_required
@role_required(['admin'])
def get_unread_orders():
    """Get unread orders (notified = 0) for notification bell"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('''
            SELECT id, order_number, customer_name, total, created_at
            FROM orders
            WHERE notified = 0 OR notified IS NULL
            ORDER BY created_at DESC
            LIMIT 50
        ''')
        orders = cursor.fetchall()
        conn.close()
        
        orders_list = []
        for order in orders:
            orders_list.append({
                'id': order['id'],
                'order_number': order['order_number'],
                'customer_name': order['customer_name'],
                'total': float(order['total']) if order['total'] else 0,
                'created_at': order['created_at']
            })
        
        return jsonify({
            'status': 'success',
            'orders': orders_list,
            'count': len(orders_list)
        })
    except Exception as e:
        app.logger.error(f"Error getting unread orders: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/orders/<order_id>/mark-read', methods=['POST'])
@login_required
@role_required(['admin'])
def mark_order_read(order_id):
    """Mark an order as read (set notified = 1)"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT id FROM orders WHERE id = ?', (order_id,))
        if not cursor.fetchone():
            conn.close()
            return jsonify({'status': 'error', 'error': 'Order not found'}), 404
        
        cursor.execute('UPDATE orders SET notified = 1 WHERE id = ?', (order_id,))
        conn.commit()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'message': f'Order {order_id} marked as read'
        })
    except Exception as e:
        app.logger.error(f"Error marking order read: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500



@app.route('/api/order/complete', methods=['POST'])
def order_complete():
    """
    Update order status and mark records as sold after successful payment.
    NO exception swallowing. If journal posting fails, the transaction
    rolls back and the endpoint returns a 500 with a traceback in the log.

    After the sale is committed, best-effort delete any Discogs listings
    for the sold records. Discogs failures NEVER fail the sale — they are
    returned in `discogs_cleanup` so the UI can warn.
    """
    app.logger.info("=" * 60)
    app.logger.info("🔄 ORDER_COMPLETE called")

    data = request.json
    app.logger.info(f"📦 Request data: {data}")

    order_id = data.get('order_id') if data else None
    transaction_id = data.get('transaction_id') if data else None

    app.logger.info(f"📋 transaction_id: {transaction_id}")
    app.logger.info(f"📋 order_id: {order_id}")

    if not order_id:
        app.logger.error("❌ Missing order_id")
        return jsonify({'status': 'error', 'error': 'Missing order_id'}), 400

    # Populated inside the transaction; used after commit for Discogs cleanup.
    record_ids = []

    conn = get_db()
    try:
        cursor = conn.cursor()

        cursor.execute(
            'SELECT id, order_status, payment_status, square_payment_id FROM orders WHERE id = ?',
            (order_id,)
        )
        order = cursor.fetchone()

        if not order:
            app.logger.error(f"❌ Order {order_id} not found")
            return jsonify({'status': 'error', 'error': 'Order not found'}), 404

        app.logger.info(f"📊 Order found: status={order['order_status']}, payment={order['payment_status']}")

        if order['order_status'] == 'completed':
            app.logger.info(f"✅ Order {order_id} already completed (idempotent)")
            return jsonify({
                'status': 'success',
                'message': 'Order already completed',
                'discogs_cleanup': {
                    'checked': 0, 'deleted': 0, 'failed': 0, 'skipped': 0,
                    'results': []
                }
            }), 200

        cursor.execute("BEGIN TRANSACTION")
        app.logger.info("🔄 Transaction started")

        cursor.execute('''
            UPDATE orders
            SET payment_status = 'paid',
                order_status = 'completed',
                updated_at = CURRENT_TIMESTAMP,
                notified = 0
            WHERE id = ?
        ''', (order_id,))
        app.logger.info(f"✅ Order updated, rows affected: {cursor.rowcount}")

        cursor.execute('SELECT record_id FROM order_items WHERE order_id = ?', (order_id,))
        order_items = cursor.fetchall()
        record_ids = [row['record_id'] for row in order_items if row['record_id'] is not None]
        app.logger.info(f"📀 Found {len(record_ids)} record(s): {record_ids}")

        if record_ids:
            placeholders = ','.join('?' for _ in record_ids)
            cursor.execute(f'''
                UPDATE records
                SET status_id = 5, date_sold = CURRENT_DATE
                WHERE id IN ({placeholders})
            ''', record_ids)
            app.logger.info(f"✅ {cursor.rowcount} records marked as sold")

        app.logger.info("🔄 Calling process_order_for_accounting()")
        cursor.execute('SELECT * FROM orders WHERE id = ?', (order_id,))
        order_row = cursor.fetchone()
        process_order_for_accounting(order_row, conn, cursor)
        app.logger.info(f"✅ Journal entry created for order {order_id}")

        conn.commit()
        app.logger.info(f"✅ Transaction committed for order {order_id}")

    except Exception:
        app.logger.error("❌ /api/order/complete raised — rolling back and re-raising")
        app.logger.error(traceback.format_exc())
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        conn.close()

    # ============================================================
    # DISCOGS CLEANUP — best-effort, never fatal.
    # Runs AFTER the sale is durable.
    # ============================================================
    discogs_cleanup = {
        'checked': len(record_ids),
        'deleted': 0,
        'failed': 0,
        'skipped': 0,
        'results': [],
    }

    if record_ids:
        try:
            TOKEN = os.environ.get('DISCOGS_USER_TOKEN')
            if not TOKEN:
                for rid in record_ids:
                    discogs_cleanup['skipped'] += 1
                    discogs_cleanup['results'].append({
                        'record_id': rid,
                        'had_listing': False,
                        'listing_id': None,
                        'status': 'skipped',
                        'error': 'Discogs token not configured',
                    })
            else:
                headers = {
                    'Authorization': f'Discogs token={TOKEN}',
                    'User-Agent': 'PigStyleMusic/1.0'
                }
                conn2 = get_db()
                try:
                    cur2 = conn2.cursor()
                    for rid in record_ids:
                        entry = {
                            'record_id': rid,
                            'had_listing': False,
                            'listing_id': None,
                            'status': 'skipped',
                            'error': None,
                        }
                        try:
                            cur2.execute(
                                'SELECT discogs_listing_id FROM records WHERE id = ?',
                                (rid,)
                            )
                            row = cur2.fetchone()
                            listing_id = row['discogs_listing_id'] if row else None

                            if not listing_id:
                                discogs_cleanup['skipped'] += 1
                                entry['status'] = 'skipped'
                                discogs_cleanup['results'].append(entry)
                                continue

                            entry['had_listing'] = True
                            entry['listing_id'] = listing_id

                            try:
                                r = requests.delete(
                                    f'https://api.discogs.com/marketplace/listings/{listing_id}',
                                    headers=headers,
                                    timeout=15
                                )
                                if r.status_code in (200, 204, 404):
                                    cur2.execute(
                                        'UPDATE records SET discogs_listing_id = NULL WHERE id = ?',
                                        (rid,)
                                    )
                                    conn2.commit()
                                    discogs_cleanup['deleted'] += 1
                                    entry['status'] = 'deleted'
                                else:
                                    discogs_cleanup['failed'] += 1
                                    entry['status'] = 'failed'
                                    entry['error'] = f'HTTP {r.status_code}: {r.text[:200]}'
                            except Exception as e:
                                discogs_cleanup['failed'] += 1
                                entry['status'] = 'failed'
                                entry['error'] = str(e)

                            discogs_cleanup['results'].append(entry)

                        except Exception as e:
                            discogs_cleanup['failed'] += 1
                            entry['status'] = 'failed'
                            entry['error'] = f'DB lookup failed: {e}'
                            discogs_cleanup['results'].append(entry)
                finally:
                    conn2.close()
        except Exception as e:
            app.logger.error(f"Discogs cleanup block raised for order {order_id}: {e}")
            app.logger.error(traceback.format_exc())

    # Confirmation email — runs AFTER the journal commit.
    # Not part of the accounting integrity guarantee.
    try:
        conn2 = get_db()
        cursor2 = conn2.cursor()
        cursor2.execute(
            'SELECT customer_name, customer_email, order_number, total FROM orders WHERE id = ?',
            (order_id,)
        )
        order_details = cursor2.fetchone()

        if order_details and order_details['customer_email']:
            email_body = f"""Thank you for your order from PigStyle Music!

Order Number: {order_details['order_number']}
Customer: {order_details['customer_name']}
Total: ${float(order_details['total']):.2f}

Your order has been confirmed and will be processed soon.

Records purchased:
"""
            cursor2.execute(
                'SELECT record_title, record_artist, price_at_time FROM order_items WHERE order_id = ?',
                (order_id,)
            )
            for item in cursor2.fetchall():
                email_body += f"  - {item['record_artist']} - {item['record_title']} (${float(item['price_at_time']):.2f})\n"

            email_body += """

Thank you for shopping at PigStyle Music!

- PigStyle Music Team
"""
            ok, msg = send_email(
                order_details['customer_email'],
                f"Order Confirmation - {order_details['order_number']}",
                email_body
            )
            if ok:
                app.logger.info(f"✅ Confirmation email sent to {order_details['customer_email']}")
            else:
                app.logger.error(f"❌ Confirmation email failed: {msg}")
        conn2.close()
    except Exception:
        app.logger.error(f"❌ Confirmation email step raised for order {order_id}:")
        app.logger.error(traceback.format_exc())

    app.logger.info(f"✅ Order {order_id} completed successfully")
    app.logger.info("=" * 60)

    return jsonify({
        'status': 'success',
        'message': f'Order completed, {len(record_ids)} records marked as sold',
        'records_sold': len(record_ids),
        'discogs_cleanup': discogs_cleanup,
    })

@app.route('/api/record-orders/unread', methods=['GET'])
@login_required
@role_required(['admin'])
def get_unread_record_orders():
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("PRAGMA table_info(record_orders)")
    columns = {row['name'] for row in cursor.fetchall()}
    has_format = 'format' in columns

    format_select = ", format" if has_format else ", NULL AS format"

    cursor.execute(f'''
        SELECT id, email, artist, title {format_select}, status, created_at
        FROM record_orders
        WHERE notified = 0 OR notified IS NULL
        ORDER BY created_at DESC
        LIMIT 50
    ''')
    rows = cursor.fetchall()
    conn.close()

    notifications = []
    for row in rows:
        notifications.append({
            'id': row['id'],
            'email': row['email'],
            'artist': row['artist'],
            'title': row['title'],
            'format': row['format'],
            'status': row['status'],
            'created_at': row['created_at']
        })

    return jsonify({
        'status': 'success',
        'notifications': notifications,
        'count': len(notifications)
    })

@app.route('/api/record-orders/unread-count', methods=['GET'])
@login_required
@role_required(['admin'])
def get_unread_record_orders_count():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT COUNT(*) as count FROM record_orders WHERE notified = 0 OR notified IS NULL')
    row = cursor.fetchone()
    conn.close()
    return jsonify({'status': 'success', 'count': row['count'] if row else 0})

@app.route('/api/record-orders/<int:order_id>/mark-read', methods=['POST'])
@login_required
@role_required(['admin'])
def mark_record_order_read(order_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('UPDATE record_orders SET notified = 1 WHERE id = ?', (order_id,))
    if cursor.rowcount == 0:
        conn.close()
        return jsonify({'status': 'error', 'error': 'Order not found'}), 404
    conn.commit()
    conn.close()
    return jsonify({'status': 'success'})

@app.route('/api/record-orders/mark-all-read', methods=['POST'])
@login_required
@role_required(['admin'])
def mark_all_record_orders_read():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('UPDATE record_orders SET notified = 1 WHERE notified = 0 OR notified IS NULL')
    updated = cursor.rowcount
    conn.commit()
    conn.close()
    return jsonify({'status': 'success', 'updated': updated})

# ==================== RECORD ORDER STATUS UPDATE / DELETE ====================

@app.route('/api/record-orders/<int:order_id>', methods=['PUT'])
@login_required
@role_required(['admin'])
def update_record_order(order_id):
    data = request.get_json() or {}
    new_status = data.get('status')

    if not new_status or not isinstance(new_status, str) or not new_status.strip():
        return jsonify({'status': 'error', 'error': 'status is required'}), 400

    conn = get_db()
    cursor = conn.cursor()

    cursor.execute('SELECT id FROM record_orders WHERE id = ?', (order_id,))
    if not cursor.fetchone():
        conn.close()
        return jsonify({'status': 'error', 'error': 'Order not found'}), 404

    cursor.execute(
        'UPDATE record_orders SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?',
        (new_status.strip(), order_id)
    )
    conn.commit()
    conn.close()

    return jsonify({'status': 'success', 'id': order_id, 'status': new_status.strip()})

@app.route('/api/record-orders/<int:order_id>', methods=['DELETE'])
@login_required
@role_required(['admin'])
def delete_record_order(order_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('DELETE FROM record_orders WHERE id = ?', (order_id,))
    if cursor.rowcount == 0:
        conn.close()
        return jsonify({'status': 'error', 'error': 'Order not found'}), 404
    conn.commit()
    conn.close()
    return jsonify({'status': 'success'})

@app.route('/api/orders/unread-count', methods=['GET'])
@login_required
@role_required(['admin'])
def get_unread_orders_count():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT COUNT(*) as count FROM orders WHERE notified = 0 OR notified IS NULL')
    row = cursor.fetchone()
    conn.close()
    return jsonify({'status': 'success', 'count': row['count'] if row else 0})

@app.route('/api/feedback/mark-all-read', methods=['POST'])
@login_required
@role_required(['admin'])
def mark_all_feedback_read():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('UPDATE feedback SET notified = 1 WHERE notified = 0 OR notified IS NULL')
    updated = cursor.rowcount
    conn.commit()
    conn.close()
    return jsonify({'status': 'success', 'updated': updated})

@app.route('/api/subscriptions/mark-all-read', methods=['POST'])
@login_required
@role_required(['admin'])
def mark_all_subscriptions_read():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('UPDATE email_subscriptions SET notified = 1 WHERE notified = 0 AND is_active = 1')
    updated = cursor.rowcount
    conn.commit()
    conn.close()
    return jsonify({'status': 'success', 'updated': updated})

@app.route('/api/orders/mark-all-read', methods=['POST'])
@login_required
@role_required(['admin'])
def mark_all_orders_read():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('UPDATE orders SET notified = 1 WHERE notified = 0 OR notified IS NULL')
    updated = cursor.rowcount
    conn.commit()
    conn.close()
    return jsonify({'status': 'success', 'updated': updated})


@app.route('/api/events', methods=['GET'])
def get_events():
    """Get all upcoming events - handles weekly recurring events"""
    try:
        from datetime import datetime, timedelta, date
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT id, title, description, event_date, image_url, rsvp_count,
                   repeat_type, created_at
            FROM events
            ORDER BY event_date ASC
        ''')
        
        rows = cursor.fetchall()
        conn.close()
        
        today = date.today()
        events = []
        
        for row in rows:
            event_date_str = row['event_date']
            if isinstance(event_date_str, str):
                if 'T' in event_date_str:
                    event_date_str = event_date_str.split('T')[0]
                try:
                    event_date = datetime.strptime(event_date_str, '%Y-%m-%d').date()
                except ValueError:
                    try:
                        event_date = datetime.strptime(row['event_date'], '%Y-%m-%d %H:%M:%S').date()
                    except:
                        app.logger.error(f"Could not parse date: {row['event_date']}")
                        continue
            else:
                event_date = event_date_str
            
            repeat_type = row['repeat_type'] or 'none'
            if repeat_type == 'weekly':
                while event_date < today:
                    event_date = event_date + timedelta(days=7)
            
            if event_date >= today:
                events.append({
                    'id': row['id'],
                    'title': row['title'] or 'Untitled Event',
                    'description': row['description'] or '',
                    'event_date': event_date.strftime('%Y-%m-%d'),  # <-- CHANGED: Sends clean date string
                    'image_url': row['image_url'] or '',
                    'rsvp_count': row['rsvp_count'] or 0,
                    'repeat_type': repeat_type,
                    'created_at': row['created_at']
                })
        
        events.sort(key=lambda x: x['event_date'])
        
        return jsonify({
            'status': 'success',
            'events': events,
            'count': len(events)
        })
        
    except Exception as e:
        app.logger.error(f"Error getting events: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500



@app.route('/api/events/<int:event_id>', methods=['GET'])
def get_event(event_id):
    """Get a single event by ID"""
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT id, title, description, event_date, image_url, rsvp_count, created_at FROM events WHERE id = ?', (event_id,))
    event = cursor.fetchone()
    conn.close()
    if event:
        return jsonify({'status': 'success', 'event': dict(event)})
    return jsonify({'status': 'error', 'error': 'Event not found'}), 404

@app.route('/api/events', methods=['POST'])
@login_required
@role_required(['admin'])
def create_event():
    """Create a new event"""
    data = request.json
    required = ['title', 'event_date']
    for field in required:
        if field not in data:
            return jsonify({'status': 'error', 'error': f'Missing field: {field}'}), 400

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO events (
            title, description, event_date, image_url
        ) VALUES (?, ?, ?, ?)
    ''', (
        data['title'],
        data.get('description', ''),
        data['event_date'],
        data.get('image_url', '')
    ))
    conn.commit()
    event_id = cursor.lastrowid
    conn.close()
    
    return jsonify({
        'status': 'success', 
        'message': 'Event created successfully',
        'id': event_id
    }), 201

@app.route('/api/events/<int:event_id>', methods=['PUT'])
@login_required
@role_required(['admin'])
def update_event(event_id):
    """Update an existing event"""
    data = request.json
    conn = get_db()
    cursor = conn.cursor()
    
    cursor.execute('SELECT id FROM events WHERE id = ?', (event_id,))
    if not cursor.fetchone():
        conn.close()
        return jsonify({'status': 'error', 'error': 'Event not found'}), 404

    cursor.execute('''
        UPDATE events SET
            title = ?,
            description = ?,
            event_date = ?,
            image_url = ?
        WHERE id = ?
    ''', (
        data['title'],
        data.get('description', ''),
        data['event_date'],
        data.get('image_url', ''),
        event_id
    ))
    conn.commit()
    conn.close()
    
    return jsonify({'status': 'success', 'message': 'Event updated successfully'})

@app.route('/api/events/<int:event_id>', methods=['DELETE'])
@login_required
@role_required(['admin'])
def delete_event(event_id):
    """Delete an event"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT id FROM events WHERE id = ?', (event_id,))
        if not cursor.fetchone():
            conn.close()
            return jsonify({'status': 'error', 'error': 'Event not found'}), 404
            
        cursor.execute('DELETE FROM events WHERE id = ?', (event_id,))
        conn.commit()
        conn.close()
        
        return jsonify({'status': 'success', 'message': 'Event deleted successfully'})
    except Exception as e:
        app.logger.error(f"Error deleting event {event_id}: {e}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/events/<int:event_id>/rsvp', methods=['POST'])
def rsvp_event(event_id):
    """RSVP to an event"""
    try:
        data = request.get_json()
        if not data:
            return jsonify({'status': 'error', 'error': 'No data provided'}), 400

        name = data.get('name', '').strip()
        email = data.get('email', '').strip().lower()

        if not email:
            return jsonify({'status': 'error', 'error': 'Email is required'}), 400
        if '@' not in email or '.' not in email:
            return jsonify({'status': 'error', 'error': 'Invalid email'}), 400

        conn = get_db()
        cursor = conn.cursor()

        cursor.execute('SELECT id FROM events WHERE id = ?', (event_id,))
        if not cursor.fetchone():
            conn.close()
            return jsonify({'status': 'error', 'error': 'Event not found'}), 404

        cursor.execute('''
            INSERT INTO event_rsvps (event_id, name, email)
            VALUES (?, ?, ?)
        ''', (event_id, name or None, email))

        cursor.execute('''
            UPDATE events
            SET rsvp_count = COALESCE(rsvp_count, 0) + 1
            WHERE id = ?
        ''', (event_id,))
        conn.commit()

        cursor.execute('SELECT rsvp_count FROM events WHERE id = ?', (event_id,))
        row = cursor.fetchone()
        new_count = row['rsvp_count'] if row else 0

        conn.close()

        return jsonify({
            'status': 'success',
            'message': 'RSVP recorded',
            'rsvp_count': new_count
        })

    except Exception as e:
        app.logger.error(f"RSVP error: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/events/<int:event_id>/rsvps', methods=['GET'])
def get_event_rsvps(event_id):
    """Get all RSVPs for a specific event."""
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT id, name, email, created_at
        FROM event_rsvps
        WHERE event_id = ?
        ORDER BY created_at DESC
    ''', (event_id,))
    rows = cursor.fetchall()
    conn.close()

    rsvps = []
    for row in rows:
        rsvps.append({
            'id': row['id'],
            'name': row['name'] or 'Anonymous',
            'email': row['email'],
            'created_at': row['created_at']
        })

    return jsonify({'status': 'success', 'rsvps': rsvps})

@app.route('/api/plaid/create-link-token', methods=['POST'])
@login_required
@role_required(['admin'])
def plaid_create_link_token():
    app.logger.info("=" * 60)
    app.logger.info("[PLAID] create-link-token called")
    try:
        client_id = os.environ.get('PLAID_CLIENT_ID')
        secret = os.environ.get('PLAID_SECRET')
        env = os.environ.get('PLAID_ENV', 'sandbox')
        app.logger.info(f"[PLAID] env={env}, client_id present={bool(client_id)}, secret present={bool(secret)}")
        
        if not client_id or not secret:
            app.logger.error("[PLAID] client_id or secret missing")
            return jsonify({'status': 'error', 'error': 'Plaid not configured'}), 500
        
        host = plaid.Environment.Production if env == 'production' else plaid.Environment.Sandbox
        configuration = plaid.Configuration(host=host, api_key={'clientId': client_id, 'secret': secret})
        api_client = plaid.ApiClient(configuration)
        client = plaid_api.PlaidApi(api_client)
        
        existing_token = get_plaid_access_token()
        app.logger.info(f"[PLAID] existing_token present: {bool(existing_token)}")
        
        user_id = str(session.get('user_id', 'admin'))
        app.logger.info(f"[PLAID] user_id={user_id}")
        
        link_request = LinkTokenCreateRequest(
            user=LinkTokenCreateRequestUser(client_user_id=user_id),
            client_name="PigStyle Music",
            products=[Products('transactions')],
            country_codes=[CountryCode('US')],
            language='en'
        )
        
        if existing_token:
            app.logger.info("[PLAID] using update mode (access_token provided)")
            link_request.access_token = existing_token
        else:
            app.logger.info("[PLAID] using new mode (no access_token)")
        
        response = client.link_token_create(link_request)
        link_token = response['link_token']
        app.logger.info(f"[PLAID] link_token created: {link_token[:20]}...")
        return jsonify({'link_token': link_token})
        
    except Exception as e:
        app.logger.error(f"[PLAID] create-link-token error: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/plaid/exchange', methods=['POST'])
@login_required
@role_required(['admin'])
def plaid_exchange():
    app.logger.info("=" * 60)
    app.logger.info("[PLAID] exchange called")
    try:
        data = request.json
        public_token = data.get('public_token')
        app.logger.info(f"[PLAID] public_token present: {bool(public_token)}")
        if not public_token:
            app.logger.error("[PLAID] public_token missing")
            return jsonify({'status': 'error', 'error': 'public_token required'}), 400
        
        client = get_plaid_client()
        app.logger.info("[PLAID] Plaid client initialized")
        
        exchange_request = ItemPublicTokenExchangeRequest(public_token=public_token)
        response = client.item_public_token_exchange(exchange_request)
        access_token = response['access_token']
        item_id = response['item_id']
        app.logger.info(f"[PLAID] exchange successful: item_id={item_id}")
        app.logger.info(f"[PLAID] access_token: {access_token[:20]}...")
        
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("INSERT OR IGNORE INTO app_config (config_key, config_value) VALUES ('plaid_access_token', '')")
        cursor.execute("INSERT OR IGNORE INTO app_config (config_key, config_value) VALUES ('plaid_item_id', '')")
        cursor.execute("UPDATE app_config SET config_value = ? WHERE config_key = 'plaid_access_token'", (access_token,))
        cursor.execute("UPDATE app_config SET config_value = ? WHERE config_key = 'plaid_item_id'", (item_id,))
        conn.commit()
        conn.close()
        app.logger.info("[PLAID] token stored in app_config")
        
        return jsonify({'status': 'success', 'item_id': item_id})
        
    except Exception as e:
        app.logger.error(f"[PLAID] exchange error: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500


# ==================== ACCOUNTING: UNBALANCED ACCOUNTS ====================

@app.route('/api/accounting/unbalanced-accounts', methods=['GET'])
@login_required
@role_required(['admin'])
def accounting_unbalanced_accounts():
    """
    Get a summary of accounts with unbalanced journal entries.
    """
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT 
                je.id AS entry_id,
                je.transaction_date,
                je.description,
                je.source_type,
                je.source_id,
                COALESCE(SUM(jl.debit_amount), 0) * 0.01 AS total_debit,
                COALESCE(SUM(jl.credit_amount), 0) * 0.01 AS total_credit,
                (COALESCE(SUM(jl.debit_amount), 0) - COALESCE(SUM(jl.credit_amount), 0)) * 0.01 AS difference,
                GROUP_CONCAT(DISTINCT a.code || ' - ' || a.name) AS accounts
            FROM journal_entries je
            JOIN journal_lines jl ON jl.journal_entry_id = je.id
            JOIN accounts a ON a.id = jl.account_id
            GROUP BY je.id, je.transaction_date, je.description, je.source_type, je.source_id
            HAVING COALESCE(SUM(jl.debit_amount), 0) != COALESCE(SUM(jl.credit_amount), 0)
            ORDER BY ABS(
                COALESCE(SUM(jl.debit_amount), 0) - COALESCE(SUM(jl.credit_amount), 0)
            ) * 0.01 DESC, je.transaction_date DESC
        ''')
        
        unbalanced_entries = cursor.fetchall()
        
        if not unbalanced_entries:
            conn.close()
            return jsonify({
                'status': 'success',
                'accounts': [],
                'message': 'All accounts are balanced'
            })
        
        entry_ids = [str(e['entry_id']) for e in unbalanced_entries]
        
        if entry_ids:
            placeholders = ','.join('?' for _ in entry_ids)
            cursor.execute(f'''
                SELECT DISTINCT
                    a.id AS account_id,
                    a.code,
                    a.name,
                    a.type,
                    COUNT(DISTINCT jl.journal_entry_id) AS unbalanced_count
                FROM journal_lines jl
                JOIN accounts a ON a.id = jl.account_id
                WHERE jl.journal_entry_id IN ({placeholders})
                GROUP BY a.id, a.code, a.name, a.type
                ORDER BY a.code
            ''', entry_ids)
            
            accounts = cursor.fetchall()
        else:
            accounts = []
        
        conn.close()
        
        return jsonify({
            'status': 'success',
            'accounts': [dict(row) for row in accounts],
            'unbalanced_entries_count': len(unbalanced_entries)
        })
        
    except Exception as e:
        app.logger.error(f"Error fetching unbalanced accounts: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500


# ==================== ACCOUNTING: UNBALANCED TRANSACTIONS DETAIL ====================

@app.route('/api/accounting/unbalanced-transactions', methods=['GET'])
@login_required
@role_required(['admin'])
def accounting_unbalanced_transactions():
    """
    Get detailed list of unbalanced transactions for a specific account.
    """
    try:
        account_id = request.args.get('account_id', type=int)
        
        if not account_id:
            return jsonify({'status': 'error', 'error': 'account_id required'}), 400
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT id, code, name FROM accounts WHERE id = ?', (account_id,))
        account = cursor.fetchone()
        if not account:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Account not found'}), 404
        
        cursor.execute('''
            SELECT 
                je.id,
                je.transaction_date,
                je.description,
                je.source_type,
                je.source_id,
                COALESCE(SUM(jl.debit_amount), 0) * 0.01 AS total_debit,
                COALESCE(SUM(jl.credit_amount), 0) * 0.01 AS total_credit,
                (COALESCE(SUM(jl.debit_amount), 0) - COALESCE(SUM(jl.credit_amount), 0)) * 0.01 AS difference,
                GROUP_CONCAT(DISTINCT a.code || ' - ' || a.name) AS accounts
            FROM journal_entries je
            JOIN journal_lines jl ON jl.journal_entry_id = je.id
            JOIN accounts a ON a.id = jl.account_id
            WHERE je.id IN (
                SELECT DISTINCT jl2.journal_entry_id
                FROM journal_lines jl2
                WHERE jl2.account_id = ?
            )
            GROUP BY je.id, je.transaction_date, je.description, je.source_type, je.source_id
            HAVING COALESCE(SUM(jl.debit_amount), 0) != COALESCE(SUM(jl.credit_amount), 0)
            ORDER BY ABS(
                COALESCE(SUM(jl.debit_amount), 0) - COALESCE(SUM(jl.credit_amount), 0)
            ) * 0.01 DESC, je.transaction_date DESC
        ''', (account_id,))
        
        transactions = cursor.fetchall()
        conn.close()
        
        result = []
        for row in transactions:
            result.append({
                'id': row['id'],
                'transaction_date': row['transaction_date'],
                'description': row['description'] or '',
                'source_type': row['source_type'] or '',
                'source_id': row['source_id'] or '',
                'total_debits': float(row['total_debit'] or 0),
                'total_credits': float(row['total_credit'] or 0),
                'difference': float(row['difference'] or 0),
                'accounts': row['accounts'] or ''
            })
        
        return jsonify({
            'status': 'success',
            'transactions': result,
            'count': len(result),
            'account': {
                'id': account['id'],
                'code': account['code'],
                'name': account['name']
            }
        })
        
    except Exception as e:
        app.logger.error(f"Error fetching unbalanced transactions: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500

# ==================== ACCOUNTING: DELETE JOURNAL ENTRY ====================

@app.route('/api/accounting/journal/<int:entry_id>', methods=['DELETE'])
@login_required
@role_required(['admin'])
def accounting_delete_journal_entry(entry_id):
    """
    Delete a journal entry and all its lines.
    """
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT id, source_type, source_id 
            FROM journal_entries 
            WHERE id = ?
        ''', (entry_id,))
        entry = cursor.fetchone()
        
        if not entry:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Journal entry not found'}), 404
        
        source_type = entry['source_type']
        source_id = entry['source_id']
        
        if source_type in ('plaid', 'historic', 'paypal'):
            if source_type == 'historic':
                cursor.execute('UPDATE bank_transactions SET processed = 0 WHERE id = ?', (int(source_id),))
        
        cursor.execute('DELETE FROM journal_lines WHERE journal_entry_id = ?', (entry_id,))
        cursor.execute('DELETE FROM journal_entries WHERE id = ?', (entry_id,))
        
        conn.commit()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'message': f'Journal entry #{entry_id} deleted successfully',
            'unposted': source_type in ('plaid', 'historic', 'paypal')
        })
        
    except Exception as e:
        app.logger.error(f"Error deleting journal entry: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/accounting/bank-transactions-full', methods=['GET'])
@login_required
@role_required(['admin'])
def bank_transactions_full():
    """Get all bank transactions with post_from and post_to account names.
       Optional filters: ?filter=unposted|posted|all&search=term
    """
    try:
        filter_param = request.args.get('filter', 'unposted')
        search_term = request.args.get('search', '').strip()
        
        conn = get_db()
        cursor = conn.cursor()
        
        query = '''
            SELECT 
                bt.id,
                bt.transaction_date,
                bt.description,
                bt.amount,
                bt.additional_info,
                bt.post_from,
                bt.post_to,
                a1.name AS post_from_account_name,
                a1.code AS post_from_account_code,
                a2.name AS post_to_account_name,
                a2.code AS post_to_account_code
            FROM bank_transactions bt
            LEFT JOIN accounts a1 ON a1.id = bt.post_from
            LEFT JOIN accounts a2 ON a2.id = bt.post_to
            WHERE 1=1
        '''
        params = []
        
        if filter_param == 'unposted':
            query += ' AND bt.post_to IS NULL'
        elif filter_param == 'posted':
            query += ' AND bt.post_to IS NOT NULL'
        
        if search_term:
            query += ' AND bt.description LIKE ?'
            params.append(f'%{search_term}%')
        
        query += ' ORDER BY bt.transaction_date DESC, bt.id DESC'
        
        cursor.execute(query, params)
        rows = cursor.fetchall()
        conn.close()
        
        transactions = []
        unprocessed_count = 0
        total_count = 0
        
        for row in rows:
            processed = row['post_to'] is not None
            if not processed:
                unprocessed_count += 1
            total_count += 1
            
            transactions.append({
                'id': row['id'],
                'transaction_date': row['transaction_date'],
                'description': row['description'],
                'amount': row['amount'],
                'additional_info': row['additional_info'],
                'processed': processed,
                'post_from': row['post_from'],
                'post_to': row['post_to'],
                'post_from_account_name': row['post_from_account_name'],
                'post_from_account_code': row['post_from_account_code'],
                'post_to_account_name': row['post_to_account_name'],
                'post_to_account_code': row['post_to_account_code']
            })
        
        return jsonify({
            'status': 'success',
            'transactions': transactions,
            'total_count': total_count,
            'unprocessed_count': unprocessed_count
        })
        
    except Exception as e:
        app.logger.error(f"Error in bank_transactions_full: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/feedback/<int:feedback_id>', methods=['DELETE'])
@login_required
@role_required(['admin'])
def delete_feedback(feedback_id):
    """Delete a feedback item (admin only)"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT id, contact_info FROM feedback WHERE id = ?', (feedback_id,))
        feedback = cursor.fetchone()
        
        if not feedback:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Feedback not found'}), 404
        
        cursor.execute('DELETE FROM feedback WHERE id = ?', (feedback_id,))
        
        conn.commit()
        conn.close()
        
        app.logger.info(f"Feedback #{feedback_id} deleted by {session.get('username', 'admin')}")
        
        return jsonify({
            'status': 'success',
            'message': f'Feedback #{feedback_id} deleted successfully'
        })
        
    except Exception as e:
        app.logger.error(f"Error deleting feedback: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/gift-card/<code>', methods=['DELETE'])
@login_required
@role_required(['admin'])
def delete_gift_card(code):
    """
    Delete a gift card and all its accounting records from journal_entries_simple.
    """
    try:
        code = code.upper().strip()
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT id, source_id 
            FROM journal_entries_simple 
            WHERE source_type = 'gift_card' AND source_id = ?
        ''', (code,))
        entry = cursor.fetchone()
        
        if not entry:
            conn.close()
            return jsonify({'status': 'error', 'error': f'Gift card {code} not found'}), 404
        
        cursor.execute('''
            DELETE FROM journal_entries_simple 
            WHERE source_id = ? 
              AND source_type IN ('gift_card', 'gift_card_redeem')
        ''', (code,))
        
        deleted_count = cursor.rowcount
        
        conn.commit()
        conn.close()
        
        app.logger.info(f"Gift card {code} deleted with {deleted_count} accounting records by {session.get('username', 'admin')}")
        
        return jsonify({
            'status': 'success',
            'message': f'Gift card {code} and all accounting records deleted successfully',
            'deleted_entries': deleted_count
        })
        
    except Exception as e:
        app.logger.error(f"Error deleting gift card {code}: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/gift-card/check-barcode', methods=['POST'])
@login_required
def check_barcode():
    """
    Check if a barcode exists in the records table (for gift card linking).
    """
    try:
        data = request.json
        code = data.get('code', '').upper().strip()
        
        if not code or len(code) < 3:
            return jsonify({
                'status': 'error',
                'error': 'Invalid barcode'
            }), 400
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT 
                r.id,
                r.artist,
                r.title,
                r.barcode,
                r.store_price,
                r.status_id,
                s.status_name
            FROM records r
            LEFT JOIN d_status s ON r.status_id = s.id
            WHERE r.barcode = ? OR r.id = ?
        ''', (code, code))
        
        record = cursor.fetchone()
        conn.close()
        
        if record:
            return jsonify({
                'status': 'success',
                'exists': True,
                'record': {
                    'id': record['id'],
                    'artist': record['artist'],
                    'title': record['title'],
                    'barcode': record['barcode'],
                    'store_price': float(record['store_price']) if record['store_price'] else 0,
                    'status_id': record['status_id'],
                    'status_name': record['status_name'] or 'Active'
                }
            })
        
        return jsonify({
            'status': 'success',
            'exists': False,
            'message': 'Barcode not found in inventory'
        })
        
    except Exception as e:
        app.logger.error(f"Error checking barcode: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

# ==================== EMAIL LIST MANAGEMENT (ADMIN) ====================

@app.route('/api/admin/email-list', methods=['GET'])
@login_required
@role_required(['admin'])
def admin_get_email_list():
    """Get all email list subscribers with pagination and search"""
    try:
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 50, type=int)
        search = request.args.get('search', '').strip()
        
        offset = (page - 1) * per_page
        
        conn = get_db()
        cursor = conn.cursor()
        
        query = '''
            SELECT rowid as id, email, datetime('now') as created_at, notified
            FROM email_list
            WHERE 1=1
        '''
        params = []
        
        if search:
            query += ' AND email LIKE ?'
            params.append(f'%{search}%')
        
        count_query = query.replace(
            'SELECT rowid as id, email, datetime(\'now\') as created_at, notified',
            'SELECT COUNT(*) as total'
        )
        cursor.execute(count_query, params)
        total = cursor.fetchone()['total']
        
        query += ' ORDER BY rowid DESC LIMIT ? OFFSET ?'
        params.extend([per_page, offset])
        
        cursor.execute(query, params)
        rows = cursor.fetchall()
        conn.close()
        
        subscribers = []
        for row in rows:
            subscribers.append({
                'id': row['id'],
                'email': row['email'],
                'created_at': row['created_at'],
                'notified': bool(row['notified']) if row['notified'] is not None else False
            })
        
        return jsonify({
            'status': 'success',
            'subscribers': subscribers,
            'total': total,
            'page': page,
            'per_page': per_page,
            'total_pages': (total + per_page - 1) // per_page if total > 0 else 1
        })
        
    except Exception as e:
        app.logger.error(f"Error getting email list: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/admin/email-list/<int:subscriber_id>', methods=['DELETE'])
@login_required
@role_required(['admin'])
def admin_delete_email_subscriber(subscriber_id):
    """Delete a subscriber from the email list"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT rowid, email FROM email_list WHERE rowid = ?', (subscriber_id,))
        subscriber = cursor.fetchone()
        
        if not subscriber:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Subscriber not found'}), 404
        
        cursor.execute('DELETE FROM email_list WHERE rowid = ?', (subscriber_id,))
        conn.commit()
        conn.close()
        
        app.logger.info(f"Email subscriber {subscriber['email']} (ID: {subscriber_id}) removed by admin")
        
        return jsonify({
            'status': 'success',
            'message': f'Subscriber {subscriber["email"]} removed successfully'
        })
        
    except Exception as e:
        app.logger.error(f"Error deleting email subscriber: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/admin/email-list/export', methods=['GET'])
@login_required
@role_required(['admin'])
def admin_export_email_list():
    """Export email list as CSV"""
    try:
        from flask import Response
        import csv
        import io
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT email FROM email_list ORDER BY rowid DESC')
        rows = cursor.fetchall()
        conn.close()
        
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(['Email'])
        
        for row in rows:
            writer.writerow([row['email']])
        
        output.seek(0)
        
        response = Response(output.getvalue(), mimetype='text/csv')
        response.headers.set('Content-Disposition', 'attachment', filename=f'email_list_{datetime.now().strftime("%Y-%m-%d")}.csv')
        return response
        
    except Exception as e:
        app.logger.error(f"Error exporting email list: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/admin/email-list/count', methods=['GET'])
@login_required
@role_required(['admin'])
def admin_email_list_count():
    """Get total count of email subscribers"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('SELECT COUNT(*) as count FROM email_list')
        result = cursor.fetchone()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'count': result['count'] if result else 0
        })
        
    except Exception as e:
        app.logger.error(f"Error getting email list count: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/admin/email-list/unread-count', methods=['GET'])
@login_required
@role_required(['admin'])
def admin_email_list_unread_count():
    """Get count of unread email subscribers (notified = 0)"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('SELECT COUNT(*) as count FROM email_list WHERE notified = 0 OR notified IS NULL')
        result = cursor.fetchone()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'count': result['count'] if result else 0
        })
        
    except Exception as e:
        app.logger.error(f"Error getting email list unread count: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/admin/email-list/mark-all-read', methods=['POST'])
@login_required
@role_required(['admin'])
def admin_email_list_mark_all_read():
    """Mark all email subscribers as read (set notified = 1)"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('UPDATE email_list SET notified = 1 WHERE notified = 0 OR notified IS NULL')
        updated = cursor.rowcount
        
        conn.commit()
        conn.close()
        
        app.logger.info(f"Marked {updated} email subscribers as read")
        
        return jsonify({
            'status': 'success',
            'message': f'Marked {updated} subscribers as read',
            'updated': updated
        })
        
    except Exception as e:
        app.logger.error(f"Error marking email list as read: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

# ==================== PUBLIC EMAIL LIST SUBSCRIBE ====================


@app.route('/api/email-list/subscribe', methods=['POST'])
def email_list_subscribe():
    """
    Subscribe an email to the email_list table.
    Expects: {"email": "user@example.com"}
    Returns: success or error message
    """
    try:
        data = request.get_json()
        
        if not data:
            return jsonify({'status': 'error', 'error': 'No data provided'}), 400
        
        email = data.get('email', '').strip().lower()
        
        if not email:
            return jsonify({'status': 'error', 'error': 'Email is required'}), 400
        
        if not re.match(r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$', email):
            return jsonify({'status': 'error', 'error': 'Invalid email address'}), 400
        
        conn = get_db()
        cursor = conn.cursor()
        
        cursor.execute('SELECT email, notified FROM email_list WHERE email = ?', (email,))
        existing = cursor.fetchone()
        if existing:
            conn.close()
            return jsonify({
                'status': 'success',
                'message': 'Email already subscribed',
                'already_subscribed': True
            }), 200
        
        cursor.execute('INSERT INTO email_list (email, notified) VALUES (?, 0)', (email,))
        conn.commit()
        conn.close()
        
        app.logger.info(f"New email list subscription: {email}")
        
        return jsonify({
            'status': 'success',
            'message': 'You are subscribed!',
            'already_subscribed': False
        }), 201
        
    except sqlite3.IntegrityError:
        return jsonify({
            'status': 'success',
            'message': 'Email already subscribed',
            'already_subscribed': True
        }), 200
    except Exception as e:
        app.logger.error(f"Email list subscription error: {str(e)}")
        return jsonify({'status': 'error', 'error': str(e)}), 500

# ==================== EBAY ENDPOINTS ====================

# ==================== EBAY ENDPOINTS ====================

@app.route('/api/ebay/auth/url', methods=['GET'])
@login_required
@role_required(['admin'])
def ebay_auth_url():
    """Return the eBay consent URL for the admin to visit."""
    client_id = os.environ.get('EBAY_CLIENT_ID')
    runame = os.environ.get('EBAY_RUNAME')
    env = os.environ.get('EBAY_ENVIRONMENT', 'sandbox')

    if not client_id or not runame:
        return jsonify({'status': 'error', 'error': 'EBAY_CLIENT_ID or EBAY_RUNAME not configured'}), 500

    auth_base = (
        'https://auth.sandbox.ebay.com/oauth2/authorize'
        if env == 'sandbox'
        else 'https://auth.ebay.com/oauth2/authorize'
    )

    scopes = ' '.join([
        'https://api.ebay.com/oauth/api_scope/sell.inventory',
        'https://api.ebay.com/oauth/api_scope/sell.account',
        'https://api.ebay.com/oauth/api_scope/sell.fulfillment',
    ])

    params = urllib.parse.urlencode({
        'client_id': client_id,
        'redirect_uri': runame,
        'response_type': 'code',
        'scope': scopes,
        'state': 'pigstyle',
    })

    return jsonify({'status': 'success', 'auth_url': f'{auth_base}?{params}'})


@app.route('/api/ebay/auth/callback', methods=['GET'])
def ebay_auth_callback():
    """eBay redirects here after consent. Stores access + refresh tokens."""
    code = request.args.get('code')
    if not code:
        return jsonify({'status': 'error', 'error': 'No authorization code received'}), 400

    client_id = os.environ.get('EBAY_CLIENT_ID')
    client_secret = os.environ.get('EBAY_CLIENT_SECRET')
    runame = os.environ.get('EBAY_RUNAME')
    env = os.environ.get('EBAY_ENVIRONMENT', 'sandbox')

    if not client_id or not client_secret or not runame:
        return jsonify({'status': 'error', 'error': 'eBay credentials not configured'}), 500

    base_url = 'https://api.sandbox.ebay.com' if env == 'sandbox' else 'https://api.ebay.com'

    auth_str = base64.b64encode(f'{client_id}:{client_secret}'.encode()).decode()

    resp = requests.post(
        f'{base_url}/identity/v1/oauth2/token',
        headers={
            'Authorization': f'Basic {auth_str}',
            'Content-Type': 'application/x-www-form-urlencoded',
        },
        data={
            'grant_type': 'authorization_code',
            'code': urllib.parse.unquote(code),
            'redirect_uri': runame,
        },
        timeout=30
    )

    if resp.status_code != 200:
        return jsonify({
            'status': 'error',
            'error': f'eBay token exchange failed ({resp.status_code}): {resp.text[:300]}'
        }), 500

    result = resp.json()
    access_token = result.get('access_token')
    refresh_token = result.get('refresh_token')
    expires_in = result.get('expires_in', 7200)

    if not access_token or not refresh_token:
        return jsonify({'status': 'error', 'error': 'eBay did not return expected tokens'}), 500

    expires_at = (datetime.now() + timedelta(seconds=expires_in - 60)).isoformat()

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("UPDATE app_config SET config_value = ? WHERE config_key = 'ebay_access_token'", (access_token,))
    cursor.execute("UPDATE app_config SET config_value = ? WHERE config_key = 'ebay_refresh_token'", (refresh_token,))
    cursor.execute("UPDATE app_config SET config_value = ? WHERE config_key = 'ebay_token_expires'", (expires_at,))
    conn.commit()
    conn.close()

    return jsonify({'status': 'success', 'message': 'eBay account connected'})

@app.route('/debug-pil')
def debug_pil():
    import sys, os
    out = {
        'python_version': sys.version,
        'sys_executable': sys.executable,
        'virtualenv': os.environ.get('VIRTUAL_ENV'),
        'sys_path': sys.path,
        'pil_check': None,
        'pil_error': None,
    }
    try:
        from PIL import Image
        out['pil_check'] = Image.__version__
    except Exception as e:
        out['pil_error'] = str(e)
    return jsonify(out)


@app.route('/api/ebay/list', methods=['POST'])
@login_required
@role_required(['admin'])
def ebay_list_item():
    """
    List a record on eBay.

    Body:
      {
        "record_id": 15449,
        "price": 12.59,
        "quantity": 1,
        "condition": "USED_EXCELLENT",       # optional, default USED_EXCELLENT
        "category_id": "176985",             # optional, overrides formats.ebay_category_id
        "location": "Bin 20/RT",             # optional, from client
        "location_index": 42                 # optional, from client
      }

    HARD REQUIREMENTS (no fallbacks — the endpoint errors):
      - record must exist
      - record.consignor_id must be NULL (consigned records cannot be listed)
      - record.format_id must resolve to a formats row with
        ebay_category_id, ebay_format_aspect, ebay_type_aspect all set
      - record.condition_disc_id must be set and resolve to a d_condition row
      - For formats with ebay_has_sleeve = 1:
          record.condition_sleeve_id must be set and resolve
          d_condition.ebay_disc_blurb and ebay_sleeve_blurb must be non-empty
      - For formats with ebay_has_sleeve = 0:
          d_condition.ebay_blurb must be non-empty
      - record must have image_large_url OR image_url set

    Image handling:
      - Prefer image_large_url, fall back to image_url.
      - Download with browser UA + Discogs Referer.
      - Upscale to 800px with PIL if longest side < 800.
      - Save to static/images/ebay/<record_id>_<hex>.jpg.
      - Use the local https://www.pigstylemusic.com/static/images/ebay/... URL.

    Description footer line includes the internal record ID, catalog
    number, SKU, and (when supplied by the client) the location display
    string and location_index:
      Cat. No. LPM 2782 · #15449 · SKU 100050 · Loc: Bin 20/RT / idx:42

    Response includes listing_id, listing_url, format_name, category_used,
    and category_label so the client can display and verify each posted item.
    """
    try:
        data = request.json or {}
        record_id = data.get('record_id')

        # --- Capture location info from client (optional) ---
        location_str = (data.get('location') or '').strip() if data.get('location') is not None else ''
        location_index = data.get('location_index')

        if not record_id:
            return jsonify({'status': 'error', 'error': 'record_id required'}), 400

        client_id = os.environ.get('EBAY_CLIENT_ID')
        client_secret = os.environ.get('EBAY_CLIENT_SECRET')
        env = os.environ.get('EBAY_ENVIRONMENT', 'sandbox')

        if not client_id or not client_secret:
            return jsonify({'status': 'error', 'error': 'eBay credentials not configured'}), 500

        base_url = 'https://api.sandbox.ebay.com' if env == 'sandbox' else 'https://api.ebay.com'

        # --- Load record + condition + format ---
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('''
            SELECT
                r.id, r.artist, r.title, r.barcode, r.catalog_number,
                r.store_price, r.image_url, r.image_large_url, r.consignor_id,
                r.discogs_release_id, r.discogs_genre_raw,
                r.condition_disc_id, r.condition_sleeve_id,
                f.name                AS format_name,
                f.ebay_category_id    AS fmt_category_id,
                f.ebay_format_aspect  AS fmt_format_aspect,
                f.ebay_type_aspect    AS fmt_type_aspect,
                f.ebay_has_sleeve     AS fmt_has_sleeve,
                cd.abbreviation       AS disc_abbr,
                cd.condition_name     AS disc_name,
                cd.ebay_disc_blurb    AS disc_blurb,
                cd.ebay_blurb         AS disc_other_blurb,
                cs.abbreviation       AS sleeve_abbr,
                cs.condition_name     AS sleeve_name,
                cs.ebay_sleeve_blurb  AS sleeve_blurb
            FROM records r
            LEFT JOIN formats f       ON r.format_id = f.id
            LEFT JOIN d_condition cd  ON r.condition_disc_id = cd.id
            LEFT JOIN d_condition cs  ON r.condition_sleeve_id = cs.id
            WHERE r.id = ?
        ''', (record_id,))
        record = cursor.fetchone()

        if not record:
            conn.close()
            return jsonify({'status': 'error', 'error': f'Record {record_id} not found'}), 404

        if record['consignor_id'] is not None:
            conn.close()
            return jsonify({'status': 'error', 'error': 'Consigned records cannot be listed'}), 400

        # --- Format validation ---
        if not record['format_name']:
            conn.close()
            return jsonify({
                'status': 'error',
                'error': f'Record {record_id} has no format_id set'
            }), 400

        if not record['fmt_category_id']:
            conn.close()
            return jsonify({
                'status': 'error',
                'error': f'Format "{record["format_name"]}" has no ebay_category_id set'
            }), 400

        if not record['fmt_format_aspect']:
            conn.close()
            return jsonify({
                'status': 'error',
                'error': f'Format "{record["format_name"]}" has no ebay_format_aspect set'
            }), 400

        if not record['fmt_type_aspect']:
            conn.close()
            return jsonify({
                'status': 'error',
                'error': f'Format "{record["format_name"]}" has no ebay_type_aspect set'
            }), 400

        # --- Condition validation ---
        if record['condition_disc_id'] is None:
            conn.close()
            return jsonify({
                'status': 'error',
                'error': f'Record {record_id} has no condition_disc_id'
            }), 400

        if not record['disc_abbr']:
            conn.close()
            return jsonify({
                'status': 'error',
                'error': f'condition_disc_id {record["condition_disc_id"]} has no abbreviation'
            }), 500

        has_sleeve = bool(record['fmt_has_sleeve'])

        if has_sleeve:
            if record['condition_sleeve_id'] is None:
                conn.close()
                return jsonify({
                    'status': 'error',
                    'error': f'Record {record_id} format "{record["format_name"]}" '
                             f'requires a sleeve condition but condition_sleeve_id is not set'
                }), 400

            if not record['sleeve_abbr']:
                conn.close()
                return jsonify({
                    'status': 'error',
                    'error': f'condition_sleeve_id {record["condition_sleeve_id"]} has no abbreviation'
                }), 500

            if not (record['disc_blurb'] or '').strip():
                conn.close()
                return jsonify({
                    'status': 'error',
                    'error': f'Condition "{record["disc_name"]}" has no ebay_disc_blurb'
                }), 400

            if not (record['sleeve_blurb'] or '').strip():
                conn.close()
                return jsonify({
                    'status': 'error',
                    'error': f'Condition "{record["sleeve_name"]}" has no ebay_sleeve_blurb'
                }), 400
        else:
            if not (record['disc_other_blurb'] or '').strip():
                conn.close()
                return jsonify({
                    'status': 'error',
                    'error': f'Condition "{record["disc_name"]}" has no ebay_blurb '
                             f'(required for non-sleeve formats)'
                }), 400

        cfg = {}
        for key in ['ebay_refresh_token', 'ebay_access_token', 'ebay_token_expires',
                    'ebay_merchant_location_key', 'ebay_fulfillment_policy_id',
                    'ebay_payment_policy_id', 'ebay_return_policy_id']:
            cursor.execute("SELECT config_value FROM app_config WHERE config_key = ?", (key,))
            row = cursor.fetchone()
            cfg[key] = row['config_value'] if row else None
        conn.close()

        if not cfg['ebay_refresh_token']:
            return jsonify({'status': 'error', 'error': 'eBay not connected. Visit /api/ebay/auth/url first.'}), 400
        for req in ['ebay_merchant_location_key', 'ebay_fulfillment_policy_id',
                    'ebay_payment_policy_id', 'ebay_return_policy_id']:
            if not cfg[req]:
                return jsonify({'status': 'error', 'error': f'{req} not configured'}), 500

        # --- Resolve source image ---
        source_image_url = None
        if record['image_large_url'] and record['image_large_url'].strip():
            source_image_url = record['image_large_url'].strip()
            app.logger.info(f"Record {record_id}: using image_large_url")
        elif record['image_url'] and record['image_url'].strip():
            source_image_url = record['image_url'].strip()
            if source_image_url.startswith('/'):
                source_image_url = f"https://www.pigstylemusic.com{source_image_url}"
            app.logger.warning(
                f"Record {record_id}: no image_large_url, falling back to image_url"
            )
        else:
            return jsonify({'status': 'error', 'error': f'Record {record_id} has no image'}), 400

        # --- Download, upscale if needed, save locally ---
        try:
            img_resp = requests.get(
                source_image_url,
                headers={
                    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                                  'AppleWebKit/537.36 (KHTML, like Gecko) '
                                  'Chrome/122.0.0.0 Safari/537.36',
                    'Accept': 'image/avif,image/webp,image/apng,image/*,*/*;q=0.8',
                    'Accept-Language': 'en-US,en;q=0.9',
                    'Referer': 'https://www.discogs.com/',
                },
                timeout=20,
                allow_redirects=True
            )
        except Exception as e:
            return jsonify({'status': 'error', 'error': f'Image download failed: {e}'}), 400

        if img_resp.status_code != 200 or not img_resp.content:
            return jsonify({
                'status': 'error',
                'error': f'Image download returned HTTP {img_resp.status_code}'
            }), 400

        try:
            from PIL import Image
            import io as _io
            img = Image.open(_io.BytesIO(img_resp.content)).convert('RGB')

            source_width = img.width
            source_height = img.height
            longest = max(img.width, img.height)
            if longest < 800:
                scale = 800.0 / longest
                new_size = (int(round(img.width * scale)), int(round(img.height * scale)))
                img = img.resize(new_size, Image.LANCZOS)
                app.logger.info(f"Upscaled image for record {record_id} from {longest}px to {new_size[0]}x{new_size[1]}")

            img_folder = os.path.join(os.path.dirname(__file__), 'static', 'images', 'ebay')
            os.makedirs(img_folder, exist_ok=True)
            filename = f"{record_id}_{uuid.uuid4().hex[:8]}.jpg"
            filepath = os.path.join(img_folder, filename)
            img.save(filepath, 'JPEG', quality=88, optimize=True)
        except Exception as e:
            app.logger.error(f"Image processing failed for record {record_id}: {e}")
            app.logger.error(traceback.format_exc())
            return jsonify({'status': 'error', 'error': f'Image processing failed: {e}'}), 500

        hosted_image_url = f"https://www.pigstylemusic.com/static/images/ebay/{filename}"

        # --- Refresh access token if expired ---
        access_token = cfg['ebay_access_token']
        need_refresh = True
        if access_token and cfg['ebay_token_expires']:
            try:
                if datetime.now() < datetime.fromisoformat(cfg['ebay_token_expires']):
                    need_refresh = False
            except Exception:
                need_refresh = True

        if need_refresh:
            auth_str = base64.b64encode(f'{client_id}:{client_secret}'.encode()).decode()
            refresh_resp = requests.post(
                f'{base_url}/identity/v1/oauth2/token',
                headers={
                    'Authorization': f'Basic {auth_str}',
                    'Content-Type': 'application/x-www-form-urlencoded',
                },
                data={'grant_type': 'refresh_token', 'refresh_token': cfg['ebay_refresh_token']},
                timeout=30
            )
            if refresh_resp.status_code != 200:
                return jsonify({
                    'status': 'error',
                    'error': f'eBay refresh failed ({refresh_resp.status_code}): {refresh_resp.text[:300]}'
                }), 500

            refresh_result = refresh_resp.json()
            access_token = refresh_result.get('access_token')
            expires_in = refresh_result.get('expires_in', 7200)
            expires_at = (datetime.now() + timedelta(seconds=expires_in - 60)).isoformat()

            conn = get_db()
            cursor = conn.cursor()
            cursor.execute("UPDATE app_config SET config_value = ? WHERE config_key = 'ebay_access_token'", (access_token,))
            cursor.execute("UPDATE app_config SET config_value = ? WHERE config_key = 'ebay_token_expires'", (expires_at,))
            conn.commit()
            conn.close()

        headers = {
            'Authorization': f'Bearer {access_token}',
            'Content-Type': 'application/json',
            'Accept': 'application/json',
            'Content-Language': 'en-US',
        }

        sku = f"PIGSTYLE-{record_id}"
        title = f"{record['artist']} - {record['title']}"
        if len(title) > 80:
            title = title[:77] + '...'

        # --- Condition line ---
        disc_str = f"{record['disc_abbr']} ({record['disc_blurb'].strip()})"
        if has_sleeve:
            sleeve_str = f"{record['sleeve_abbr']} ({record['sleeve_blurb'].strip()})"
            condition_html = (
                f"<strong>Media:</strong> {disc_str} &nbsp;|&nbsp; "
                f"<strong>Sleeve:</strong> {sleeve_str}"
            )
            condition_description = f"Media: {disc_str}. Sleeve: {sleeve_str}."[:1000]
        else:
            disc_str = f"{record['disc_abbr']} ({record['disc_other_blurb'].strip()})"
            condition_html = f"<strong>Media:</strong> {disc_str}"
            condition_description = f"Media: {disc_str}."[:1000]

        # --- Format line ---
        format_line = f"{record['fmt_format_aspect']}, {record['fmt_type_aspect']}"

        # --- Footer reference line (catalog, id, sku, location, idx) ---
        ref_bits = []
        if record['catalog_number']:
            ref_bits.append(f"Cat. No. {record['catalog_number']}")
        ref_bits.append(f"#{record['id']}")
        if record['barcode']:
            ref_bits.append(f"SKU {record['barcode']}")

        loc_bits = []
        if location_str:
            loc_bits.append(location_str)
        if location_index is not None:
            loc_bits.append(f"idx:{location_index}")
        if loc_bits:
            ref_bits.append(f"Loc: {' / '.join(loc_bits)}")

        ref_line = " · ".join(ref_bits)

        description = (
            f"<h3 style=\"margin:0 0 6px 0;\">{record['artist']} - {record['title']}</h3>"
            f"<p style=\"margin:0 0 6px 0;\"><strong>Format:</strong> {format_line}</p>"
            f"<p style=\"margin:0 0 6px 0;\">{condition_html}</p>"
            f"<p style=\"margin:0 0 6px 0;\">Pre-owned. Sold as described. "
            f"All records are visually graded.</p>"
            f"<p style=\"margin:0 0 6px 0;\">"
            f"<em>Note: images are stock photos, not the actual item.</em> "
            f"Message us if you'd like pictures of the exact copy you'll receive."
            f"</p>"
            + (f"<p style=\"margin:0;font-size:0.9em;color:#555;\">{ref_line}</p>" if ref_line else "")
            + f"<p style=\"margin:6px 0 0 0;font-size:0.9em;color:#555;\">— PigStyle Music</p>"
        )

        # --- Aspects from DB ---
        aspects = {
            'Artist': [record['artist'] or 'Unknown'],
            'Format': [record['fmt_format_aspect']],
            'Type':   [record['fmt_type_aspect']],
        }
        genre_raw = (record['discogs_genre_raw'] or '').strip()
        if genre_raw:
            genres = [g.strip() for g in genre_raw.split('/') if g.strip()]
            if genres:
                aspects['Genre'] = genres

        # --- Category ---
        category_to_use = str(data.get('category_id') or record['fmt_category_id'])

        product_block = {
            'title': title,
            'description': description,
            'aspects': aspects,
            'imageUrls': [hosted_image_url],
        }

        inventory_payload = {
            'product': product_block,
            'condition': data.get('condition', 'USED_EXCELLENT'),
            'conditionDescription': condition_description,
            'availability': {
                'shipToLocationAvailability': {
                    'quantity': int(data.get('quantity', 1))
                }
            },
        }

        inv_resp = requests.put(
            f'{base_url}/sell/inventory/v1/inventory_item/{sku}',
            headers=headers,
            json=inventory_payload,
            timeout=30
        )
        if inv_resp.status_code not in (200, 201, 204):
            return jsonify({
                'status': 'error',
                'error': f'eBay inventory item failed ({inv_resp.status_code}): {inv_resp.text[:500]}'
            }), 400

        offers_resp = requests.get(
            f'{base_url}/sell/inventory/v1/offer?sku={sku}',
            headers=headers,
            timeout=30
        )
        if offers_resp.status_code == 200:
            for existing in offers_resp.json().get('offers', []):
                existing_offer_id = existing.get('offerId')
                if existing_offer_id:
                    requests.delete(
                        f'{base_url}/sell/inventory/v1/offer/{existing_offer_id}',
                        headers=headers,
                        timeout=30
                    )

        offer_resp = requests.post(
            f'{base_url}/sell/inventory/v1/offer',
            headers=headers,
            json={
                'sku': sku,
                'marketplaceId': 'EBAY_US',
                'format': 'FIXED_PRICE',
                'availableQuantity': int(data.get('quantity', 1)),
                'categoryId': category_to_use,
                'listingDescription': description,
                'listingPolicies': {
                    'fulfillmentPolicyId': cfg['ebay_fulfillment_policy_id'],
                    'paymentPolicyId': cfg['ebay_payment_policy_id'],
                    'returnPolicyId': cfg['ebay_return_policy_id'],
                },
                'pricingSummary': {
                    'price': {
                        'value': str(data.get('price', record['store_price'])),
                        'currency': 'USD',
                    }
                },
                'merchantLocationKey': cfg['ebay_merchant_location_key'],
            },
            timeout=30
        )
        if offer_resp.status_code not in (200, 201):
            return jsonify({
                'status': 'error',
                'error': f'eBay offer failed ({offer_resp.status_code}): {offer_resp.text[:500]}'
            }), 400

        offer_id = offer_resp.json().get('offerId')
        if not offer_id:
            return jsonify({'status': 'error', 'error': 'eBay did not return an offerId'}), 500

        pub_resp = requests.post(
            f'{base_url}/sell/inventory/v1/offer/{offer_id}/publish',
            headers=headers,
            timeout=30
        )
        if pub_resp.status_code not in (200, 201):
            return jsonify({
                'status': 'error',
                'error': f'eBay publish failed ({pub_resp.status_code}): {pub_resp.text[:500]}'
            }), 400

        listing_id = None
        listing_url = None
        try:
            pub_data = pub_resp.json()
            listing_id = pub_data.get('listingId')
            if listing_id:
                listing_url = f"https://www.ebay.com/itm/{listing_id}"
        except Exception as e:
            app.logger.warning(f"Record {record_id}: could not parse publish response for listingId: {e}")

        return jsonify({
            'status': 'success',
            'message': f'Listed on eBay: {title}',
            'offer_id': offer_id,
            'listing_id': listing_id,
            'listing_url': listing_url,
            'source_image_url': source_image_url,
            'hosted_image_url': hosted_image_url,
            'source_image_width': source_width,
            'source_image_height': source_height,
            'format_name': record['format_name'],
            'category_used': category_to_use,
            'category_label': format_line,
        })

    except Exception as e:
        app.logger.error(f'eBay listing error: {str(e)}')
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500


# ==================== EBAY: END ALL ACTIVE LISTINGS ====================

@app.route('/api/ebay/end-all-active', methods=['POST'])
@login_required
@role_required(['admin'])
def ebay_end_all_active():
    import re
    import time as _time

    try:
        data = request.json or {}
        sleep_ms = int(data.get('sleep_ms', 500))

        client_id = os.environ.get('EBAY_CLIENT_ID')
        client_secret = os.environ.get('EBAY_CLIENT_SECRET')
        env = os.environ.get('EBAY_ENVIRONMENT', 'sandbox')

        if not client_id or not client_secret:
            return jsonify({'status': 'error', 'error': 'eBay credentials not configured'}), 500

        api_base = 'https://api.sandbox.ebay.com' if env == 'sandbox' else 'https://api.ebay.com'
        trading_url = 'https://api.sandbox.ebay.com/ws/api.dll' if env == 'sandbox' else 'https://api.ebay.com/ws/api.dll'

        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("SELECT config_value FROM app_config WHERE config_key = 'ebay_refresh_token'")
        row = cursor.fetchone()
        refresh_token = row['config_value'] if row else None

        cursor.execute("SELECT config_value FROM app_config WHERE config_key = 'ebay_access_token'")
        row = cursor.fetchone()
        access_token = row['config_value'] if row else None

        cursor.execute("SELECT config_value FROM app_config WHERE config_key = 'ebay_token_expires'")
        row = cursor.fetchone()
        expires_str = row['config_value'] if row else None
        conn.close()

        if not refresh_token:
            return jsonify({'status': 'error', 'error': 'eBay not connected'}), 400

        need_refresh = True
        if access_token and expires_str:
            try:
                if datetime.now() < datetime.fromisoformat(expires_str):
                    need_refresh = False
            except Exception:
                need_refresh = True

        if need_refresh:
            auth_str = base64.b64encode(f'{client_id}:{client_secret}'.encode()).decode()
            r = requests.post(
                f'{api_base}/identity/v1/oauth2/token',
                headers={
                    'Authorization': f'Basic {auth_str}',
                    'Content-Type': 'application/x-www-form-urlencoded',
                },
                data={
                    'grant_type': 'refresh_token',
                    'refresh_token': refresh_token,
                    'scope': 'https://api.ebay.com/oauth/api_scope/sell.inventory',
                },
                timeout=30
            )
            if r.status_code != 200:
                return jsonify({'status': 'error', 'error': f'token refresh failed: {r.text[:300]}'}), 500
            rj = r.json()
            access_token = rj['access_token']
            expires_at = (datetime.now() + timedelta(seconds=rj.get('expires_in', 7200) - 60)).isoformat()
            conn = get_db()
            cursor = conn.cursor()
            cursor.execute("UPDATE app_config SET config_value = ? WHERE config_key = 'ebay_access_token'", (access_token,))
            cursor.execute("UPDATE app_config SET config_value = ? WHERE config_key = 'ebay_token_expires'", (expires_at,))
            conn.commit()
            conn.close()

        # ---- Collect all active item IDs ----
        item_ids = []
        page = 1
        while page <= 50:
            body = f"""<?xml version="1.0" encoding="utf-8"?>
<GetMyeBaySellingRequest xmlns="urn:ebay:apis:eBLBaseComponents">
  <ActiveList>
    <Include>true</Include>
    <Pagination>
      <EntriesPerPage>200</EntriesPerPage>
      <PageNumber>{page}</PageNumber>
    </Pagination>
  </ActiveList>
  <ErrorLanguage>en_US</ErrorLanguage>
  <WarningLevel>High</WarningLevel>
</GetMyeBaySellingRequest>"""
            try:
                resp = requests.post(
                    trading_url,
                    headers={
                        'X-EBAY-API-CALL-NAME': 'GetMyeBaySelling',
                        'X-EBAY-API-SITEID': '0',
                        'X-EBAY-API-COMPATIBILITY-LEVEL': '1193',
                        'X-EBAY-API-IAF-TOKEN': access_token,
                        'Content-Type': 'text/xml',
                    },
                    data=body,
                    timeout=60
                )
            except Exception as e:
                return jsonify({'status': 'error', 'error': f'network: {e}'}), 500

            text = resp.text
            if '<Ack>Failure</Ack>' in text:
                m = re.search(r'<LongMessage>(.*?)</LongMessage>', text)
                return jsonify({'status': 'error', 'error': m.group(1) if m else text[:200]}), 500

            ids_on_page = re.findall(r'<ItemID>(\d+)</ItemID>', text)
            if not ids_on_page:
                break
            item_ids.extend(ids_on_page)
            if len(ids_on_page) < 200:
                break
            page += 1

        seen = set()
        unique_ids = []
        for i in item_ids:
            if i not in seen:
                seen.add(i)
                unique_ids.append(i)

        # ---- End each ----
        ended = 0
        failed = 0
        errors = []

        for n, item_id in enumerate(unique_ids, start=1):
            body = f"""<?xml version="1.0" encoding="utf-8"?>
<EndItemRequest xmlns="urn:ebay:apis:eBLBaseComponents">
  <ItemID>{item_id}</ItemID>
  <EndingReason>NotAvailable</EndingReason>
  <ErrorLanguage>en_US</ErrorLanguage>
  <WarningLevel>High</WarningLevel>
</EndItemRequest>"""

            try:
                resp = requests.post(
                    trading_url,
                    headers={
                        'X-EBAY-API-CALL-NAME': 'EndItem',
                        'X-EBAY-API-SITEID': '0',
                        'X-EBAY-API-COMPATIBILITY-LEVEL': '1193',
                        'X-EBAY-API-IAF-TOKEN': access_token,
                        'Content-Type': 'text/xml',
                    },
                    data=body,
                    timeout=60
                )
                text = resp.text
            except Exception as e:
                failed += 1
                errors.append({'item_id': item_id, 'error': f'network: {e}'})
                continue

            if 'Invalid access token' in text or 'IAF token' in text:
                auth_str = base64.b64encode(f'{client_id}:{client_secret}'.encode()).decode()
                rr = requests.post(
                    f'{api_base}/identity/v1/oauth2/token',
                    headers={
                        'Authorization': f'Basic {auth_str}',
                        'Content-Type': 'application/x-www-form-urlencoded',
                    },
                    data={
                        'grant_type': 'refresh_token',
                        'refresh_token': refresh_token,
                        'scope': 'https://api.ebay.com/oauth/api_scope/sell.inventory',
                    },
                    timeout=30
                )
                if rr.status_code == 200:
                    rj = rr.json()
                    access_token = rj['access_token']
                    expires_at = (datetime.now() + timedelta(seconds=rj.get('expires_in', 7200) - 60)).isoformat()
                    conn = get_db()
                    cursor = conn.cursor()
                    cursor.execute("UPDATE app_config SET config_value = ? WHERE config_key = 'ebay_access_token'", (access_token,))
                    cursor.execute("UPDATE app_config SET config_value = ? WHERE config_key = 'ebay_token_expires'", (expires_at,))
                    conn.commit()
                    conn.close()
                    try:
                        resp = requests.post(
                            trading_url,
                            headers={
                                'X-EBAY-API-CALL-NAME': 'EndItem',
                                'X-EBAY-API-SITEID': '0',
                                'X-EBAY-API-COMPATIBILITY-LEVEL': '1193',
                                'X-EBAY-API-IAF-TOKEN': access_token,
                                'Content-Type': 'text/xml',
                            },
                            data=body,
                            timeout=60
                        )
                        text = resp.text
                    except Exception as e:
                        failed += 1
                        errors.append({'item_id': item_id, 'error': f'retry: {e}'})
                        continue

            if '<Ack>Success</Ack>' in text or '<Ack>Warning</Ack>' in text:
                ended += 1
            else:
                m = re.search(r'<LongMessage>(.*?)</LongMessage>', text)
                failed += 1
                errors.append({'item_id': item_id, 'error': m.group(1) if m else text[:200]})

            if sleep_ms > 0 and n < len(unique_ids):
                _time.sleep(sleep_ms / 1000.0)

        return jsonify({
            'status': 'success',
            'found': len(unique_ids),
            'ended': ended,
            'failed': failed,
            'errors': errors[:50]
        })

    except Exception as e:
        app.logger.error(f'eBay end-all-active error: {str(e)}')
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500


@app.route('/api/ebay/connection-status', methods=['GET'])
@login_required
@role_required(['admin'])
def ebay_connection_status():
    """Report whether eBay is connected and, if so, the seller's username."""
    try:
        conn = get_db()
        cursor = conn.cursor()

        cursor.execute("SELECT config_value FROM app_config WHERE config_key = 'ebay_refresh_token'")
        row = cursor.fetchone()
        refresh_token = row['config_value'] if row else None

        if not refresh_token:
            conn.close()
            return jsonify({'status': 'success', 'connected': False, 'username': None})

        # Attempt to fetch the username via /sell/account/v1/privilege
        access_token = None
        cursor.execute("SELECT config_value FROM app_config WHERE config_key = 'ebay_access_token'")
        row = cursor.fetchone()
        access_token = row['config_value'] if row else None

        cursor.execute("SELECT config_value FROM app_config WHERE config_key = 'ebay_token_expires'")
        row = cursor.fetchone()
        expires_at_str = row['config_value'] if row else None

        conn.close()

        # If access token is expired, refresh it
        need_refresh = True
        if access_token and expires_at_str:
            try:
                if datetime.now() < datetime.fromisoformat(expires_at_str):
                    need_refresh = False
            except Exception:
                need_refresh = True

        env = os.environ.get('EBAY_ENVIRONMENT', 'sandbox')
        base_url = 'https://api.sandbox.ebay.com' if env == 'sandbox' else 'https://api.ebay.com'
        client_id = os.environ.get('EBAY_CLIENT_ID')
        client_secret = os.environ.get('EBAY_CLIENT_SECRET')

        if need_refresh and client_id and client_secret:
            auth_str = base64.b64encode(f'{client_id}:{client_secret}'.encode()).decode()
            refresh_resp = requests.post(
                f'{base_url}/identity/v1/oauth2/token',
                headers={
                    'Authorization': f'Basic {auth_str}',
                    'Content-Type': 'application/x-www-form-urlencoded',
                },
                data={'grant_type': 'refresh_token', 'refresh_token': refresh_token},
                timeout=30
            )
            if refresh_resp.status_code == 200:
                result = refresh_resp.json()
                access_token = result.get('access_token')
                expires_in = result.get('expires_in', 7200)
                expires_at = (datetime.now() + timedelta(seconds=expires_in - 60)).isoformat()

                conn2 = get_db()
                cur2 = conn2.cursor()
                cur2.execute("UPDATE app_config SET config_value = ? WHERE config_key = 'ebay_access_token'", (access_token,))
                cur2.execute("UPDATE app_config SET config_value = ? WHERE config_key = 'ebay_token_expires'", (expires_at,))
                conn2.commit()
                conn2.close()

        # If we still don't have an access token, report connected but unknown
        if not access_token:
            return jsonify({
                'status': 'success',
                'connected': True,
                'username': None,
                'note': 'Token present but could not refresh — reauthorize if listings fail'
            })

        # Fetch seller username
        username = None
        try:
            priv_resp = requests.get(
                f'{base_url}/sell/account/v1/privilege',
                headers={
                    'Authorization': f'Bearer {access_token}',
                    'Accept': 'application/json',
                },
                timeout=15
            )
            if priv_resp.status_code == 200:
                priv = priv_resp.json()
                username = priv.get('sellerRegistrationCompleted') and priv.get('username')
                # Some payloads omit username; fall back to any seller id
                if not username:
                    username = priv.get('username')
        except Exception as e:
            app.logger.warning(f'eBay privilege lookup failed: {e}')

        return jsonify({'status': 'success', 'connected': True, 'username': username})

    except Exception as e:
        app.logger.error(f'eBay connection status error: {str(e)}')
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/static/images/ebay/<path:filename>')
def serve_ebay_image(filename):
    ebay_folder = os.path.join(os.path.dirname(__file__), 'static', 'images', 'ebay')
    return send_from_directory(ebay_folder, filename)

    """
    Post every eligible record in the given locations to Discogs.
    Body: { "location_ids": [13, 14, ...] }
    """
    try:
        data = request.json or {}
        location_ids = data.get('location_ids', [])

        if not location_ids:
            return jsonify({'status': 'error', 'error': 'location_ids required'}), 400

        placeholders = ','.join('?' for _ in location_ids)

        conn = get_db()
        cursor = conn.cursor()
        cursor.execute(f'''
            SELECT id, store_price, created_at
            FROM records
            WHERE status_id = 2
              AND location_id IN ({placeholders})
              AND consignor_id IS NULL
              AND store_price > 0
              AND created_at IS NOT NULL
            ORDER BY id
        ''', location_ids)
        rows = cursor.fetchall()
        conn.close()

        if not rows:
            return jsonify({
                'status': 'success',
                'success': 0,
                'failed': 0,
                'errors': [],
                'message': 'No eligible records in selected locations'
            })

        markup = float(_get_config_value('PRICING_MARKUP_PERCENT'))
        step = float(_get_config_value('PRICING_PRICE_STEP'))
        max_md = float(_get_config_value('PRICING_MAX_MARKDOWN'))

        success = 0
        failed = 0
        errors = []

        for row in rows:
            record_id = row['id']
            try:
                created = row['created_at']
                if isinstance(created, str):
                    created = datetime.strptime(created.split('T')[0], '%Y-%m-%d')
                days_old = (datetime.now() - created).days
                weeks_old = max(0, days_old // 7)

                floor = -abs(max_md)
                eff_markup = markup - (weeks_old * step)
                eff_markup = max(floor, eff_markup)
                price = round(float(row['store_price']) * (1 + eff_markup / 100), 2)

                conn2 = get_db()
                cursor2 = conn2.cursor()
                cursor2.execute('''
                    SELECT r.id, r.artist, r.title, r.catalog_number, r.notes,
                           r.discogs_release_id,
                           cd.condition_name AS disc_condition_name,
                           cs.condition_name AS sleeve_condition_name
                    FROM records r
                    LEFT JOIN d_condition cd ON r.condition_disc_id = cd.id
                    LEFT JOIN d_condition cs ON r.condition_sleeve_id = cs.id
                    WHERE r.id = ?
                ''', (record_id,))
                rec = cursor2.fetchone()
                conn2.close()

                if not rec:
                    failed += 1
                    errors.append(f'Record #{record_id}: not found')
                    continue

                payload = {
                    'record': {
                        'id': rec['id'],
                        'artist': rec['artist'] or 'Unknown',
                        'title': rec['title'] or 'Unknown',
                        'catalog_number': rec['catalog_number'] or '',
                        'media_condition': rec['disc_condition_name'] or 'Very Good Plus (VG+)',
                        'sleeve_condition': rec['sleeve_condition_name'] or 'Very Good Plus (VG+)',
                        'price': price,
                        'notes': rec['notes'] or '',
                        'discogs_release_id': rec['discogs_release_id']
                    }
                }

                r = requests.post(
                    'http://localhost:5000/api/discogs/create-listing-single',
                    json=payload,
                    headers={'Authorization': request.headers.get('Authorization', '')},
                    cookies=request.cookies,
                    timeout=60
                )

                try:
                    body = r.json()
                except Exception:
                    body = {}

                if r.status_code == 200 and body.get('success'):
                    success += 1
                else:
                    failed += 1
                    errors.append(f'Record #{record_id}: {body.get("error") or r.text[:200]}')

                time.sleep(3)  # Discogs rate limit

            except Exception as e:
                failed += 1
                errors.append(f'Record #{record_id}: {str(e)}')

        return jsonify({
            'status': 'success',
            'success': success,
            'failed': failed,
            'errors': errors
        })

    except Exception as e:
        app.logger.error(f'Discogs bulk list error: {str(e)}')
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500



AENT_CATALOG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'aent_catalog.tab')
AENT_INDEX_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'aent_index.db')


@app.route('/api/aent/refresh-catalog', methods=['POST'])
def aent_refresh_catalog():
    """
    Download the AENT catalog zip from FTP, extract the .tab to
    AENT_CATALOG_FILE, then rebuild the SQLite index (AENT_INDEX_FILE).

    Response:
        200 {status:'success', size_bytes, refreshed_at, row_count}
        500 {status:'error', error}
    """
    FTP_HOST = os.environ.get('FTP_HOST', 'ftp.aent.com')
    FTP_USER = os.environ.get('FTP_USER', 'ajrsha')
    FTP_PASS = os.environ.get('FTP_PASS', '')
    FTP_PORT = int(os.environ.get('FTP_PORT', 21))
    AENT_CATALOG_REMOTE = '/datadist/aecdata12.zip'
    AENT_CATALOG_MEMBER = 'aecprda12.tab'

    try:
        from ftplib import FTP
        import zipfile
        import io

        ftp = FTP()
        ftp.connect(FTP_HOST, FTP_PORT, timeout=120)
        ftp.login(FTP_USER, FTP_PASS)
        ftp.cwd(os.path.dirname(AENT_CATALOG_REMOTE) or '/')

        buf = io.BytesIO()
        ftp.retrbinary(f'RETR {os.path.basename(AENT_CATALOG_REMOTE)}', buf.write)
        ftp.quit()
        buf.seek(0)

        # Extract the .tab from the zip
        with zipfile.ZipFile(buf) as zf:
            names = zf.namelist()
            member = None
            for n in names:
                if n.lower().endswith(AENT_CATALOG_MEMBER.lower()):
                    member = n
                    break
            if not member:
                return jsonify({
                    'status': 'error',
                    'error': f'{AENT_CATALOG_MEMBER} not found in zip (members: {names[:5]})'
                }), 500
            os.makedirs(os.path.dirname(AENT_CATALOG_FILE), exist_ok=True)
            with zf.open(member) as src, open(AENT_CATALOG_FILE, 'wb') as dst:
                dst.write(src.read())

        size_bytes = os.path.getsize(AENT_CATALOG_FILE)

        # ---- Rebuild the SQLite index inline ----
        tmp_path = AENT_INDEX_FILE + '.building'
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
            conn = sqlite3.connect(tmp_path)
            cur = conn.cursor()
            cur.execute('PRAGMA synchronous = OFF')
            cur.execute('PRAGMA journal_mode = MEMORY')
            cur.execute('PRAGMA temp_store = MEMORY')
            cur.execute('''
                CREATE TABLE aent (
                    id        INTEGER PRIMARY KEY AUTOINCREMENT,
                    catno     TEXT,
                    artist    TEXT,
                    title     TEXT,
                    upc       TEXT,
                    wholesale REAL,
                    retail    REAL
                )
            ''')

            CAT_IDX = 1
            ARTIST_IDX = 5
            TITLE_IDX = 6
            WHOLESALE_IDX = 11
            RETAIL_IDX = 12
            UPC_IDX = 13

            def _num(parts, idx):
                if idx >= len(parts):
                    return None
                v = parts[idx].replace('$', '').replace(',', '').strip()
                if not v:
                    return None
                try:
                    return float(v)
                except ValueError:
                    return None

            batch = []
            row_count = 0
            with open(AENT_CATALOG_FILE, 'r', encoding='utf-8', errors='replace') as fh:
                for ln in fh:
                    if not ln or not ln.strip():
                        continue
                    parts = ln.rstrip('\n').split('\t')
                    if len(parts) <= CAT_IDX:
                        continue
                    catno_v = parts[CAT_IDX].strip()
                    upc_v_raw = parts[UPC_IDX].strip() if UPC_IDX < len(parts) else ''
                    upc_v = ''.join(ch for ch in upc_v_raw if ch.isdigit())
                    batch.append((
                        catno_v,
                        parts[ARTIST_IDX].strip() if ARTIST_IDX < len(parts) else None,
                        parts[TITLE_IDX].strip() if TITLE_IDX < len(parts) else None,
                        upc_v or None,
                        _num(parts, WHOLESALE_IDX),
                        _num(parts, RETAIL_IDX),
                    ))
                    if len(batch) >= 5000:
                        cur.executemany(
                            'INSERT INTO aent (catno, artist, title, upc, wholesale, retail) '
                            'VALUES (?, ?, ?, ?, ?, ?)',
                            batch
                        )
                        row_count += len(batch)
                        batch.clear()
                if batch:
                    cur.executemany(
                        'INSERT INTO aent (catno, artist, title, upc, wholesale, retail) '
                        'VALUES (?, ?, ?, ?, ?, ?)',
                        batch
                    )
                    row_count += len(batch)

            cur.execute('CREATE INDEX idx_aent_upc ON aent(upc)')
            cur.execute('CREATE INDEX idx_aent_catno ON aent(catno)')
            cur.execute('CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)')
            cur.execute('INSERT INTO meta (key, value) VALUES (?, ?)', ('row_count', str(row_count)))
            cur.execute('INSERT INTO meta (key, value) VALUES (?, ?)',
                        ('source_mtime', str(os.path.getmtime(AENT_CATALOG_FILE))))
            conn.commit()
            conn.close()
            os.replace(tmp_path, AENT_INDEX_FILE)
            app.logger.info(f"AENT index rebuilt: {row_count} rows -> {AENT_INDEX_FILE}")
        except Exception as e:
            app.logger.error(f"AENT index rebuild failed: {e}")
            app.logger.error(traceback.format_exc())
            try:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
            except OSError:
                pass
            return jsonify({
                'status': 'error',
                'error': f'Catalog downloaded but index rebuild failed: {e}'
            }), 500

        return jsonify({
            'status': 'success',
            'size_bytes': size_bytes,
            'refreshed_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'row_count': row_count,
        })

    except Exception as e:
        app.logger.error(f"aent catalog refresh error: {e}")
        app.logger.error(traceback.format_exc())
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/api/aent/status', methods=['GET'])
def aent_status():
    """Report whether the catalog cache exists and how old it is."""
    exists = os.path.exists(AENT_CATALOG_FILE)
    info = {'status': 'success', 'catalog_cached': exists}
    if exists:
        st = os.stat(AENT_CATALOG_FILE)
        info['size_bytes'] = st.st_size
        info['modified_at'] = datetime.fromtimestamp(st.st_mtime).strftime('%Y-%m-%d %H:%M:%S')
    return jsonify(info)

if __name__ == '__main__': 
    app.run(debug=True, port=5000)