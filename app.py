from flask import Flask, render_template, request, redirect, url_for, session, jsonify
import sqlite3
import hashlib
import os
from datetime import datetime

app = Flask(__name__)
app.secret_key = 'fintech2024secretkey'

DB = 'wallet.db'

def get_db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        balance REAL DEFAULT 5000.0,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS transactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        type TEXT NOT NULL,
        category TEXT NOT NULL,
        amount REAL NOT NULL,
        description TEXT,
        date TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(user_id) REFERENCES users(id)
    )''')
    conn.commit()
    conn.close()

def hash_password(p):
    return hashlib.sha256(p.encode()).hexdigest()

@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

@app.route('/register', methods=['GET', 'POST'])
def register():
    error = None
    if request.method == 'POST':
        name = request.form['name']
        email = request.form['email']
        password = hash_password(request.form['password'])
        try:
            conn = get_db()
            conn.execute('INSERT INTO users (name, email, password) VALUES (?, ?, ?)', (name, email, password))
            conn.commit()
            conn.close()
            return redirect(url_for('login'))
        except:
            error = 'Email already exists!'
    return render_template('register.html', error=error)

@app.route('/login', methods=['GET', 'POST'])
def login():
    error = None
    if request.method == 'POST':
        email = request.form['email']
        password = hash_password(request.form['password'])
        conn = get_db()
        user = conn.execute('SELECT * FROM users WHERE email=? AND password=?', (email, password)).fetchone()
        conn.close()
        if user:
            session['user_id'] = user['id']
            session['user_name'] = user['name']
            return redirect(url_for('dashboard'))
        else:
            error = 'Invalid email or password!'
    return render_template('login.html', error=error)

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    conn = get_db()
    user = conn.execute('SELECT * FROM users WHERE id=?', (session['user_id'],)).fetchone()
    transactions = conn.execute('SELECT * FROM transactions WHERE user_id=? ORDER BY date DESC LIMIT 5', (session['user_id'],)).fetchall()
    
    # Stats
    total_income = conn.execute("SELECT COALESCE(SUM(amount),0) FROM transactions WHERE user_id=? AND type='income'", (session['user_id'],)).fetchone()[0]
    total_expense = conn.execute("SELECT COALESCE(SUM(amount),0) FROM transactions WHERE user_id=? AND type='expense'", (session['user_id'],)).fetchone()[0]
    
    # Category wise expenses
    categories = conn.execute("SELECT category, SUM(amount) as total FROM transactions WHERE user_id=? AND type='expense' GROUP BY category", (session['user_id'],)).fetchall()
    
    # Monthly data for chart
    monthly = conn.execute("""
        SELECT strftime('%m', date) as month, type, SUM(amount) as total 
        FROM transactions WHERE user_id=? 
        GROUP BY month, type ORDER BY month
    """, (session['user_id'],)).fetchall()
    
    conn.close()
    return render_template('dashboard.html', user=user, transactions=transactions,
                           total_income=total_income, total_expense=total_expense,
                           categories=categories, monthly=monthly)

@app.route('/add', methods=['GET', 'POST'])
def add_transaction():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    if request.method == 'POST':
        t_type = request.form['type']
        category = request.form['category']
        amount = float(request.form['amount'])
        description = request.form['description']
        conn = get_db()
        conn.execute('INSERT INTO transactions (user_id, type, category, amount, description) VALUES (?, ?, ?, ?, ?)',
                     (session['user_id'], t_type, category, amount, description))
        if t_type == 'income':
            conn.execute('UPDATE users SET balance = balance + ? WHERE id=?', (amount, session['user_id']))
        else:
            conn.execute('UPDATE users SET balance = balance - ? WHERE id=?', (amount, session['user_id']))
        conn.commit()
        conn.close()
        return redirect(url_for('dashboard'))
    return render_template('add.html')

@app.route('/transactions')
def transactions():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    conn = get_db()
    all_tx = conn.execute('SELECT * FROM transactions WHERE user_id=? ORDER BY date DESC', (session['user_id'],)).fetchall()
    conn.close()
    return render_template('transactions.html', transactions=all_tx)

@app.route('/send_money', methods=['GET', 'POST'])
def send_money():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    msg = None
    if request.method == 'POST':
        recipient_email = request.form['email']
        amount = float(request.form['amount'])
        conn = get_db()
        sender = conn.execute('SELECT * FROM users WHERE id=?', (session['user_id'],)).fetchone()
        recipient = conn.execute('SELECT * FROM users WHERE email=?', (recipient_email,)).fetchone()
        if not recipient:
            msg = ('error', 'Recipient not found!')
        elif sender['balance'] < amount:
            msg = ('error', 'Insufficient balance!')
        elif recipient['id'] == session['user_id']:
            msg = ('error', 'Cannot send to yourself!')
        else:
            conn.execute('UPDATE users SET balance = balance - ? WHERE id=?', (amount, session['user_id']))
            conn.execute('UPDATE users SET balance = balance + ? WHERE id=?', (amount, recipient['id']))
            conn.execute('INSERT INTO transactions (user_id, type, category, amount, description) VALUES (?, ?, ?, ?, ?)',
                         (session['user_id'], 'expense', 'Transfer', amount, f'Sent to {recipient["name"]}'))
            conn.execute('INSERT INTO transactions (user_id, type, category, amount, description) VALUES (?, ?, ?, ?, ?)',
                         (recipient['id'], 'income', 'Transfer', amount, f'Received from {sender["name"]}'))
            conn.commit()
            msg = ('success', f'PKR {amount:,.0f} sent to {recipient["name"]} successfully!')
        conn.close()
    conn2 = get_db()
    user = conn2.execute('SELECT balance FROM users WHERE id=?', (session['user_id'],)).fetchone()
    conn2.close()
    return render_template('send_money.html', msg=msg, session_balance=user['balance'])

if __name__ == '__main__':
    init_db()
    app.run(debug=True)
