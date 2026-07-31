from flask import Flask, render_template, request, redirect, url_for, session, flash
import sqlite3
import datetime
import csv
import random

app = Flask(__name__)
app.secret_key = "banking_system_super_secret_key"

# --- DATABASE SETUP ---
def init_db():
    conn = sqlite3.connect('database.db')
    cursor = conn.cursor()
    
    # Users table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            account_number TEXT PRIMARY KEY,
            email TEXT UNIQUE,
            password TEXT NOT NULL,
            role TEXT NOT NULL,
            pin TEXT NOT NULL,
            current_balance REAL DEFAULT 0.0,
            account_status INTEGER DEFAULT 1,
            is_approved INTEGER DEFAULT 0
        )
    ''')

    # Loans table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS loans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            acc_num TEXT,
            amount REAL,
            status TEXT DEFAULT 'PENDING',
            request_date TEXT
        )
    ''')
    
    # Default Accounts Creation (If not exists)
    cursor.execute("SELECT * FROM users WHERE role='Admin'")
    if not cursor.fetchone():
        cursor.execute("INSERT INTO users VALUES ('9999', 'admin@bank.com', 'admin123', 'Admin', '1234', 0.0, 1, 1)")

    cursor.execute("SELECT * FROM users WHERE role='Manager'")
    if not cursor.fetchone():
        cursor.execute("INSERT INTO users VALUES ('8888', 'manager@bank.com', 'manager123', 'Manager', '1234', 0.0, 1, 1)")

    cursor.execute("SELECT * FROM users WHERE role='Teller'")
    if not cursor.fetchone():
        cursor.execute("INSERT INTO users VALUES ('7777', 'teller@bank.com', 'teller123', 'Teller', '1234', 0.0, 1, 1)")

    conn.commit()
    conn.close()

init_db()

# --- ACTIVITY & AUDIT LOG HELPER ---
def log_activity(acc_num, action, amount, status, remarks=""):
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open('all_activities.csv', 'a', newline='') as file:
        writer = csv.writer(file)
        writer.writerow([timestamp, acc_num, action, amount, status, remarks])

# ==========================================
# 🏠 ROOT ROUTE
# ==========================================
@app.route('/')
def index():
    return redirect(url_for('login'))

# ==========================================
# 🔑 AUTHENTICATION & REGISTRATION
# ==========================================

# --- Register Route (Staff Auto-Approve Enabled) ---
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        email = request.form.get('email', '').strip()
        role = request.form.get('role', 'Customer')
        password = request.form.get('password', '').strip()
        confirm_password = request.form.get('confirm_password', '').strip()

        if password != confirm_password:
            flash("Passwords do not match!", "danger")
            return redirect(url_for('register'))

        acc_num = str(random.randint(100000, 999999))
        default_pin = "1234"

        is_approved = 1 if role in ['Teller', 'Manager', 'Admin'] else 0

        conn = sqlite3.connect('database.db')
        cursor = conn.cursor()
        try:
            cursor.execute('''
                INSERT INTO users (account_number, email, password, role, pin, current_balance, account_status, is_approved)
                VALUES (?, ?, ?, ?, ?, 0.0, 1, ?)
            ''', (acc_num, email, password, role, default_pin, is_approved))
            conn.commit()
            conn.close()

            if is_approved == 1:
                flash(f"Registration Successful ({role})! Account Auto-Approved. You can login now.", "success")
            else:
                flash(f"Registration Successful ({role})! Acc No: {acc_num}. Waiting for Approval.", "info")

            return redirect(url_for('login'))
        except sqlite3.IntegrityError:
            conn.close()
            flash("This Email Address is already registered!", "danger")

    return render_template('register.html')

# --- Login Route ---
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email'].strip()
        password = request.form['password'].strip()

        conn = sqlite3.connect('database.db')
        cursor = conn.cursor()
        cursor.execute("SELECT account_number, role, account_status, is_approved FROM users WHERE email=? AND password=?", (email, password))
        user = cursor.fetchone()
        conn.close()

        if user:
            acc_no, role, status, is_approved = user
            if is_approved == 0:
                flash("Your account is pending approval by Manager/Admin!", "warning")
            elif status == 0:
                flash("Account is FROZEN! Please contact branch manager.", "danger")
            else:
                session['acc_num'] = acc_no
                session['email'] = email
                session['role'] = role  
                
                flash(f"Welcome Back! Logged in as [{role}]", "success")
                
                # Role-Based Redirection
                if role == 'Customer':
                    return redirect(url_for('customer_dashboard'))
                elif role == 'Teller':
                    return redirect(url_for('teller_dashboard'))
                elif role == 'Manager':
                    return redirect(url_for('manager_dashboard'))
                elif role == 'Admin':
                    return redirect(url_for('admin_dashboard'))
        else:
            flash("Invalid Email Address or Password!", "danger")

    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    flash("Successfully logged out.", "info")
    return redirect(url_for('login'))


# ==========================================
# 👤 CUSTOMER DASHBOARD
# ==========================================
@app.route('/customer/dashboard')
def customer_dashboard():
    if 'acc_num' not in session or session.get('role') != 'Customer':
        return redirect(url_for('login'))

    conn = sqlite3.connect('database.db')
    cursor = conn.cursor()
    cursor.execute("SELECT current_balance FROM users WHERE account_number=?", (session['acc_num'],))
    balance = cursor.fetchone()[0]
    conn.close()

    history = []
    try:
        with open('all_activities.csv', 'r') as file:
            reader = csv.reader(file)
            for row in reader:
                if len(row) >= 4 and row[1] == session['acc_num']:
                    history.append(row)
    except FileNotFoundError:
        pass

    return render_template('customer_dashboard.html', balance=balance, history=history[::-1])

@app.route('/customer/action', methods=['POST'])
def customer_action():
    if 'acc_num' not in session or session.get('role') != 'Customer':
        return redirect(url_for('login'))

    action_type = request.form['action_type']
    acc_num = session['acc_num']
    
    conn = sqlite3.connect('database.db')
    cursor = conn.cursor()
    cursor.execute("SELECT current_balance, pin FROM users WHERE account_number=?", (acc_num,))
    cust_bal, cust_pin = cursor.fetchone()

    if action_type == 'deposit':
        amount = float(request.form['amount'])
        if amount > 0:
            new_bal = cust_bal + amount
            cursor.execute("UPDATE users SET current_balance=? WHERE account_number=?", (new_bal, acc_num))
            log_activity(acc_num, "DEPOSIT", amount, "SUCCESS", "Online Deposit")
            flash(f"Deposited ${amount:.2f} successfully!", "success")

    elif action_type == 'withdraw':
        amount = float(request.form['amount'])
        pin_input = request.form.get('pin', '')
        if pin_input != cust_pin:
            flash("Incorrect Security PIN!", "danger")
        elif amount <= cust_bal:
            new_bal = cust_bal - amount
            cursor.execute("UPDATE users SET current_balance=? WHERE account_number=?", (new_bal, acc_num))
            log_activity(acc_num, "WITHDRAW", amount, "SUCCESS", "Online Withdrawal")
            flash(f"Withdrew ${amount:.2f} successfully!", "success")
        else:
            flash("Insufficient Balance!", "danger")

    elif action_type == 'transfer':
        target_acc = request.form['target_acc'].strip()
        amount = float(request.form['amount'])
        cursor.execute("SELECT current_balance, account_status FROM users WHERE account_number=?", (target_acc,))
        target = cursor.fetchone()

        if not target or target[1] == 0:
            flash("Target Account Invalid or Frozen!", "danger")
        elif cust_bal < amount:
            flash("Insufficient Funds for Transfer!", "danger")
        else:
            cursor.execute("UPDATE users SET current_balance = current_balance - ? WHERE account_number=?", (amount, acc_num))
            cursor.execute("UPDATE users SET current_balance = current_balance + ? WHERE account_number=?", (amount, target_acc))
            log_activity(acc_num, "TRANSFER_OUT", amount, "SUCCESS", f"Sent to #{target_acc}")
            log_activity(target_acc, "TRANSFER_IN", amount, "SUCCESS", f"Received from #{acc_num}")
            flash(f"Transferred ${amount:.2f} to Account #{target_acc}!", "success")

    elif action_type == 'recharge':
        phone = request.form['phone']
        amount = float(request.form['amount'])
        if cust_bal >= amount:
            new_bal = cust_bal - amount
            cursor.execute("UPDATE users SET current_balance=? WHERE account_number=?", (new_bal, acc_num))
            log_activity(acc_num, "MOBILE_RECHARGE", amount, "SUCCESS", f"Recharged to {phone}")
            flash(f"Mobile Recharge of ${amount:.2f} to {phone} successful!", "success")
        else:
            flash("Insufficient Balance!", "danger")

    elif action_type == 'bill_pay':
        bill_type = request.form['bill_type']
        amount = float(request.form['amount'])
        if cust_bal >= amount:
            new_bal = cust_bal - amount
            cursor.execute("UPDATE users SET current_balance=? WHERE account_number=?", (new_bal, acc_num))
            log_activity(acc_num, "BILL_PAYMENT", amount, "SUCCESS", f"Paid {bill_type}")
            flash(f"Paid {bill_type} Bill of ${amount:.2f} successfully!", "success")
        else:
            flash("Insufficient Balance!", "danger")

    elif action_type == 'request_loan':
        amount = float(request.form['amount'])
        today = datetime.datetime.now().strftime("%Y-%m-%d")
        cursor.execute("INSERT INTO loans (acc_num, amount, status, request_date) VALUES (?, ?, 'PENDING', ?)", (acc_num, amount, today))
        log_activity(acc_num, "LOAN_REQUEST", amount, "PENDING", "Submitted for Approval")
        flash(f"Loan Request of ${amount:.2f} submitted to Manager!", "info")

    conn.commit()
    conn.close()
    return redirect(url_for('customer_dashboard'))

# ==========================================
# 💵 TELLER DASHBOARD & OPERATIONS
# ==========================================

@app.route('/teller/dashboard')
def teller_dashboard():
   
    if 'acc_num' not in session or session.get('role') != 'Teller':
        return redirect(url_for('login'))

    conn = sqlite3.connect('database.db')
    cursor = conn.cursor()

    
    cursor.execute("SELECT SUM(current_balance) FROM users")
    total_bank_balance = cursor.fetchone()[0] or 0.0

   
    transactions = []
    try:
        cursor.execute("SELECT timestamp, target_acc, action_type, amount, status FROM all_activities ORDER BY id DESC LIMIT 5")
        transactions = cursor.fetchall()
    except sqlite3.OperationalError:
        pass

    conn.close()

    return render_template('teller_dashboard.html', total_bal=total_bank_balance, transactions=transactions)


@app.route('/teller/search', methods=['POST'])
def teller_search():
    if 'acc_num' not in session or session.get('role') != 'Teller':
        return redirect(url_for('login'))

    acc_num = request.form.get('acc_num')

    conn = sqlite3.connect('database.db')
    cursor = conn.cursor()
    
    
    cursor.execute("SELECT account_number, email, current_balance, account_status FROM users WHERE account_number=?", (acc_num,))
    searched_user = cursor.fetchone()
    
   
    cursor.execute("SELECT SUM(current_balance) FROM users")
    total_bank_balance = cursor.fetchone()[0] or 0.0

    cursor.execute("SELECT timestamp, target_acc, action_type, amount, status FROM all_activities ORDER BY id DESC LIMIT 5")
    transactions = cursor.fetchall()

    conn.close()

    if not searched_user:
        flash("Customer account not found!", "danger")

    return render_template('teller_dashboard.html', total_bal=total_bank_balance, searched_user=searched_user, transactions=transactions)


@app.route('/teller/transaction', methods=['POST'])
def teller_transaction():
    if 'acc_num' not in session or session.get('role') != 'Teller':
        return redirect(url_for('login'))

    target_acc = request.form.get('target_acc')
    action_type = request.form.get('action_type') 
    amount = float(request.form.get('amount'))
    pin = request.form.get('pin')

    conn = sqlite3.connect('database.db')
    cursor = conn.cursor()

    cursor.execute("SELECT current_balance, pin, account_status FROM users WHERE account_number=?", (target_acc,))
    user = cursor.fetchone()

    if not user:
        flash("Target account not found!", "danger")
        conn.close()
        return redirect(url_for('teller_dashboard'))

    current_balance, user_pin, account_status = user

    if account_status == 0:
        flash("Account is frozen! Transactions not allowed.", "danger")
        conn.close()
        return redirect(url_for('teller_dashboard'))

    if action_type == 'deposit':
        new_balance = current_balance + amount
        cursor.execute("UPDATE users SET current_balance=? WHERE account_number=?", (new_balance, target_acc))
        
        
        try:
            cursor.execute("INSERT INTO all_activities (timestamp, acc_num, action_type, amount, status, remarks) VALUES (datetime('now', 'localtime'), ?, 'Teller Deposit', ?, 'Success', 'Cash deposited by teller')", (target_acc, amount))
        except sqlite3.OperationalError:
            pass

        conn.commit()
        flash(f"Successfully deposited ${amount} to Account #{target_acc}", "success")

    elif action_type == 'withdraw':
        if str(user_pin) != str(pin):
            flash("Incorrect customer PIN!", "danger")
            conn.close()
            return redirect(url_for('teller_dashboard'))

        if current_balance < amount:
            flash("Insufficient balance in customer account!", "danger")
            conn.close()
            return redirect(url_for('teller_dashboard'))

        new_balance = current_balance - amount
        cursor.execute("UPDATE users SET current_balance=? WHERE account_number=?", (new_balance, target_acc))
        
        try:
            cursor.execute("INSERT INTO all_activities (timestamp, acc_num, action_type, amount, status, remarks) VALUES (datetime('now', 'localtime'), ?, 'Teller Withdraw', ?, 'Success', 'Cash withdrawn by teller')", (target_acc, amount))
        except sqlite3.OperationalError:
            pass

        conn.commit()
        flash(f"Successfully withdrew ${amount} from Account #{target_acc}", "success")

    conn.close()
    return redirect(url_for('teller_dashboard'))

# ==========================================
# 👔 MANAGER DASHBOARD
# ==========================================
@app.route('/manager/dashboard')
def manager_dashboard():
    if 'acc_num' not in session or session.get('role') not in ['Manager', 'Admin']:
        return redirect(url_for('login'))

    conn = sqlite3.connect('database.db')
    cursor = conn.cursor()

    cursor.execute("SELECT account_number, email, role FROM users WHERE is_approved=0")
    pending_accounts = cursor.fetchall()

    cursor.execute("SELECT id, acc_num, amount, status, request_date FROM loans")
    all_loans = cursor.fetchall()

    conn.close()
    return render_template('manager_dashboard.html', pending_accounts=pending_accounts, loans=all_loans)

@app.route('/manager/approve_acc/<acc_num>')
def manager_approve_account(acc_num):
    if 'acc_num' not in session or session.get('role') not in ['Manager', 'Admin']:
        return redirect(url_for('login'))

    conn = sqlite3.connect('database.db')
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET is_approved=1 WHERE account_number=?", (acc_num,))
    conn.commit()
    conn.close()

    log_activity(acc_num, "ACCOUNT_APPROVED", 0.0, "SUCCESS", f"Approved by Manager #{session['acc_num']}")
    flash(f"Account #{acc_num} Approved Successfully!", "success")
    return redirect(url_for('manager_dashboard'))

@app.route('/manager/process_loan/<int:loan_id>/<action>')
def manager_process_loan(loan_id, action):
    if 'acc_num' not in session or session.get('role') not in ['Manager', 'Admin']:
        return redirect(url_for('login'))

    conn = sqlite3.connect('database.db')
    cursor = conn.cursor()
    cursor.execute("SELECT acc_num, amount, status FROM loans WHERE id=?", (loan_id,))
    loan = cursor.fetchone()

    if loan and loan[2] == 'PENDING':
        acc_num, amount = loan[0], loan[1]
        if action == 'approve':
            cursor.execute("UPDATE loans SET status='APPROVED' WHERE id=?", (loan_id,))
            cursor.execute("UPDATE users SET current_balance = current_balance + ? WHERE account_number=?", (amount, acc_num))
            log_activity(acc_num, "LOAN_DISBURSED", amount, "SUCCESS", f"Approved Loan #{loan_id}")
            flash(f"Loan #{loan_id} Approved & Disbursed!", "success")
        elif action == 'reject':
            cursor.execute("UPDATE loans SET status='REJECTED' WHERE id=?", (loan_id,))
            log_activity(acc_num, "LOAN_REJECTED", amount, "SUCCESS", f"Rejected Loan #{loan_id}")
            flash(f"Loan #{loan_id} Rejected!", "danger")
        conn.commit()

    conn.close()
    return redirect(url_for('manager_dashboard'))


# ==========================================
# 👑 ADMIN DASHBOARD
# ==========================================
@app.route('/admin/dashboard')
def admin_dashboard():
    if 'acc_num' not in session or session.get('role') != 'Admin':
        return redirect(url_for('login'))

    conn = sqlite3.connect('database.db')
    cursor = conn.cursor()

    cursor.execute("SELECT account_number, email, role, current_balance, account_status, is_approved FROM users")
    all_users = cursor.fetchall()

    cursor.execute("SELECT COUNT(*) FROM users WHERE role='Customer'")
    total_customers = cursor.fetchone()[0]

    cursor.execute("SELECT SUM(current_balance) FROM users")
    total_bank_balance = cursor.fetchone()[0] or 0.0

    conn.close()
    return render_template('admin_dashboard.html', users=all_users, total_cust=total_customers, total_bal=total_bank_balance)

@app.route('/admin/delete_user/<acc_num>')
def admin_delete_user(acc_num):
    if 'acc_num' not in session or session.get('role') != 'Admin':
        return redirect(url_for('login'))

    if acc_num == session['acc_num']:
        flash("Cannot delete active Admin!", "danger")
        return redirect(url_for('admin_dashboard'))

    conn = sqlite3.connect('database.db')
    cursor = conn.cursor()
    cursor.execute("DELETE FROM users WHERE account_number=?", (acc_num,))
    conn.commit()
    conn.close()

    flash(f"User #{acc_num} deleted from system!", "danger")
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/toggle_freeze/<acc_num>')
def admin_toggle_freeze(acc_num):
    if 'acc_num' not in session or session.get('role') != 'Admin':
        return redirect(url_for('login'))

    conn = sqlite3.connect('database.db')
    cursor = conn.cursor()
    cursor.execute("SELECT account_status FROM users WHERE account_number=?", (acc_num,))
    status = cursor.fetchone()[0]

    new_status = 0 if status == 1 else 1
    cursor.execute("UPDATE users SET account_status=? WHERE account_number=?", (new_status, acc_num))
    conn.commit()
    conn.close()

    flash(f"Account #{acc_num} status updated!", "warning")
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/approve_acc/<acc_num>')
def admin_approve_acc(acc_num):
    if 'acc_num' not in session or session.get('role') != 'Admin':
        return redirect(url_for('login'))

    conn = sqlite3.connect('database.db')
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET is_approved=1 WHERE account_number=?", (acc_num,))
    conn.commit()
    conn.close()

    flash(f"Account #{acc_num} Approved!", "success")
    return redirect(url_for('admin_dashboard'))


if __name__ == '__main__':
    app.run(debug=True)