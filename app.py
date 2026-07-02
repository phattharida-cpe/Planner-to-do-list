from flask import Flask, render_template, request, redirect, url_for, flash, session
from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager, UserMixin, login_user, 
    login_required, logout_user, current_user
)
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, date, timedelta
from flask_apscheduler import APScheduler
import calendar
import requests
import json
import secrets
import os

class Config:
    SECRET_KEY = os.urandom(24) 
    SQLALCHEMY_DATABASE_URI = 'sqlite:///project_planner.db'
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SCHEDULER_API_ENABLED = True

app = Flask(__name__)
app.config.from_object(Config())

LINE_CHANNEL_ACCESS_TOKEN = "igsdZd2LvKOXtbRQWuVHXKzKHMyJQC3ZGe8wGGHBi3hSbIhawWpOanz47QWIrNBoBbqFapb/gAX/J6BcFekMtkN20NXIlQoDgqDURGmTDwSEItAUNuicMTwbMhdM1KoUpEYy6c/lbH67SLAjG06UNQdB04t89/1O/w1cDnyilFU="

LINE_LOGIN_CHANNEL_ID = "2008591602"
LINE_LOGIN_CHANNEL_SECRET = "72da211698ff083485106d80bb2b339f"
LINE_LOGIN_CALLBACK_URL = "http://localhost:5000/callback"

db = SQLAlchemy(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login' 
login_manager.login_message = ""

scheduler = APScheduler()
scheduler.init_app(app)

if not app.debug or os.environ.get("WERKZEUG_RUN_MAIN") == "true":
    scheduler.start()


@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True) 
    username = db.Column(db.String(20), unique=True, nullable=False) 
    password_hash = db.Column(db.String(128), nullable=False)
    line_user_id = db.Column(db.String(100), nullable=True)
    tasks = db.relationship('Task', backref='owner', lazy='dynamic')

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Task(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text)
    due_date = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    status = db.Column(db.String(20), default='Pending') 
    notification_time = db.Column(db.DateTime, nullable=True)
    notification_sent = db.Column(db.Boolean, default=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    is_done = db.Column(db.Boolean, default=False)


with app.app_context():
    db.create_all()

def get_thai_month_name(month_num):
    month_names = [
        "January", "February", "March", "April", "May", "June",
        "July", "August", "September", "October", "November", "December"
    ]
    return month_names[month_num - 1]

def send_line_oa_message(target_user_id, message_text):
    if not target_user_id: return
    
    url = 'https://api.line.me/v2/bot/message/push'
    headers = {
        'Content-Type': 'application/json',
        'Authorization': f'Bearer {LINE_CHANNEL_ACCESS_TOKEN}'
    }
    payload = {
        "to": target_user_id, 
        "messages": [{"type": "text", "text": message_text}]
    }
    try:
        requests.post(url, headers=headers, data=json.dumps(payload))
    except Exception as e:
        print(f"Error sending LINE: {e}")

@scheduler.task('interval', id='check_notifications', seconds=5)
def check_notifications():
    with app.app_context():
        now = datetime.now()
        pending_tasks = db.session.query(Task, User).join(User).filter(
            Task.notification_time != None,
            Task.notification_time <= now,
            Task.notification_sent == False,
            User.line_user_id != None
        ).all()

        for task, user in pending_tasks:
            if task.description == "" :
                msg = f"Remind: {task.title}\nDeadline: {task.due_date.strftime('%d/%m/%Y')}"
            else :
                msg = f"Remind: {task.title}\ndetails: {task.description}\nDeadline: {task.due_date.strftime('%d/%m/%Y')}"
            
            send_line_oa_message(user.line_user_id, msg)
            task.notification_sent = True
            print(f"-> Notification  {user.username} completed")
        
        if pending_tasks:
            db.session.commit()

@app.route('/connect_line')
@login_required
def connect_line():
    state = secrets.token_urlsafe(16)
    session['oauth_state'] = state
    login_url = f"https://access.line.me/oauth2/v2.1/authorize?response_type=code&client_id={LINE_LOGIN_CHANNEL_ID}&redirect_uri={LINE_LOGIN_CALLBACK_URL}&state={state}&scope=profile%20openid"
    return redirect(login_url)

@app.route('/callback')
@login_required
def callback():
    if request.args.get('state') != session.get('oauth_state'):
        flash('Something went wrong (State mismatch)', 'danger')
        return redirect(url_for('index'))

    code = request.args.get('code')
    if not code:
        flash("Didn't receive the code from LINE", 'danger')
        return redirect(url_for('index'))

    token_url = 'https://api.line.me/oauth2/v2.1/token'
    headers = {'Content-Type': 'application/x-www-form-urlencoded'}
    data = {
        'grant_type': 'authorization_code',
        'code': code,
        'redirect_uri': LINE_LOGIN_CALLBACK_URL,
        'client_id': LINE_LOGIN_CHANNEL_ID,
        'client_secret': LINE_LOGIN_CHANNEL_SECRET
    }
    
    try:
        res = requests.post(token_url, headers=headers, data=data)
        token_json = res.json()
        
        if 'access_token' not in token_json:
            flash('LINE connection failed', 'danger')
            return redirect(url_for('index'))
            
        access_token = token_json['access_token']
        profile_url = 'https://api.line.me/v2/profile'
        headers = {'Authorization': f'Bearer {access_token}'}
        res = requests.get(profile_url, headers=headers)
        profile_json = res.json()
        
        line_user_id = profile_json.get('userId')
        
        if line_user_id:
            current_user.line_user_id = line_user_id
            db.session.commit()
            flash('LINE connection is now complete!', 'success')
    except Exception as e:
        flash(f'Something went wrong: {e}', 'danger')
    
    return redirect(url_for('index'))

@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated: return redirect(url_for('index'))
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        confirm_password = request.form['confirm_password']
        if password != confirm_password:
             flash("Passwords don't match", 'danger')
             return redirect(url_for('register'))
        if User.query.filter_by(username=username).first():
            flash('Username is unavailable', 'danger')
            return redirect(url_for('register'))
        new_user = User(username=username)
        new_user.set_password(password)
        db.session.add(new_user)
        db.session.commit()
        flash('Registration successful!', 'success')
        return redirect(url_for('login'))
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated: return redirect(url_for('index'))
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        user = User.query.filter_by(username=username).first()
        if user and user.check_password(password):
            login_user(user)
            return redirect(url_for('index'))
        else:
            flash('The password is incorrect.', 'danger')
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

@app.route('/dashboard')
@login_required
def dashboard():
    all_tasks = Task.query.filter_by(user_id=current_user.id).all()
    
    total_tasks = len(all_tasks)
    events_count = sum(1 for t in all_tasks if t.status == 'Event')
    pending_tasks = sum(1 for t in all_tasks if t.status == 'Pending')
    in_progress_tasks = sum(1 for t in all_tasks if t.status == 'In Progress')
    completed_tasks = sum(1 for t in all_tasks if t.status == 'Completed')
    
    today = datetime.now()
    deadline_limit = today + timedelta(days=3)
    urgent_tasks = Task.query.filter(
        Task.user_id == current_user.id,
        Task.status.in_(['Pending', 'In Progress']),
        Task.due_date >= today,
        Task.due_date <= deadline_limit
    ).all()

    return render_template('dashboard.html', 
                           total=total_tasks,
                           events=events_count, 
                           pending=pending_tasks,
                           progress=in_progress_tasks,
                           completed=completed_tasks,
                           urgent=urgent_tasks)

@app.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    if request.method == 'POST':
        current_password = request.form.get('current_password')
        new_password = request.form.get('new_password')
        confirm_password = request.form.get('confirm_password')

        if not current_user.check_password(current_password):
            flash('The current password is incorrect.', 'danger')
        elif new_password != confirm_password:
            flash('New password and confirmation do not match', 'danger')
        else:
            current_user.set_password(new_password)
            db.session.commit()
            flash('Password changed successfully!', 'success')
        return redirect(url_for('profile'))

    return render_template('profile.html')

@app.route('/disconnect_line')
@login_required
def disconnect_line():
    current_user.line_user_id = None
    db.session.commit()
    flash('LINE connection has been successfully disconnected.', 'warning')
    return redirect(url_for('profile'))

@app.route('/focus')
@login_required
def focus():
    tasks = Task.query.filter(
        Task.user_id == current_user.id, 
        Task.status.in_(['Pending', 'In Progress', 'General']) # เพิ่ม General ให้เลือกโฟกัสได้
    ).all()
    
    return render_template('focus.html', tasks=tasks)

@app.route('/', defaults={'year': None, 'month': None})
@app.route('/<int:year>/<int:month>')
@login_required 
def index(year, month):
    if year is None: today = date.today(); year, month = today.year, today.month
    
    cal = calendar.Calendar(firstweekday=calendar.SUNDAY)
    month_days = cal.monthdatescalendar(year, month)
    
    start_of_month = date(year, month, 1)
    last_day = calendar.monthrange(year, month)[1]
    end_of_month = date(year, month, last_day)

    tasks = Task.query.filter(
        Task.user_id == current_user.id,
        Task.due_date >= datetime.combine(start_of_month, datetime.min.time()),
        Task.due_date <= datetime.combine(end_of_month, datetime.max.time()),
        Task.status != 'General'
    ).all()

    tasks_by_date = {}
    for task in tasks:
        day_str = task.due_date.strftime('%Y-%m-%d')
        if day_str not in tasks_by_date: tasks_by_date[day_str] = []
        tasks_by_date[day_str].append(task)
    
    selected_date_str = request.args.get('selected_date')
    if selected_date_str:
        try:
            current_view_date = datetime.strptime(selected_date_str, '%Y-%m-%d').date()
        except ValueError:
            current_view_date = date.today()
    else:
        current_view_date = date.today()

    prev_view_date = current_view_date - timedelta(days=1)
    next_view_date = current_view_date + timedelta(days=1)

    start_of_day = datetime.combine(current_view_date, datetime.min.time())
    end_of_day = datetime.combine(current_view_date, datetime.max.time())

    todo_tasks = Task.query.filter(
        Task.user_id == current_user.id,
        Task.due_date >= start_of_day, 
        Task.due_date <= end_of_day, 
        Task.status.in_(['Pending', 'In Progress', 'Event', 'General'])
    ).order_by(Task.due_date.asc()).all()
    
    confirm_delete_id = request.args.get('delete_id', type=int)
    
    curr = date(year, month, 1)
    prev = curr - timedelta(days=1)
    next_m = (curr + timedelta(days=32)).replace(day=1)
    
    return render_template('index.html',
                           year=year, month=month, month_name=get_thai_month_name(month),
                           display_year=year + 543, month_days=month_days, tasks_by_date=tasks_by_date,
                           todo_tasks=todo_tasks, current_view_date=current_view_date,
                           prev_view_date=prev_view_date,
                           next_view_date=next_view_date,
                           prev_year=prev.year, prev_month=prev.month,
                           confirm_delete_id=confirm_delete_id, # ส่งค่า ID ที่จะลบ
                           next_year=next_m.year, next_month=next_m.month, today=date.today())


@app.route('/add_task', methods=['GET', 'POST'])
@login_required
def add_task():
    if request.method == 'POST':
        title = request.form['title']
        description = request.form.get('description')
        due_date_str = request.form['due_date']
        notify_str = request.form.get('notification_time')
        status = request.form.get('status', 'Pending')

        
        try:
            due_date = datetime.strptime(due_date_str, '%Y-%m-%d')
            notify_dt = datetime.strptime(notify_str, '%Y-%m-%dT%H:%M') if notify_str else None
            
            new_task = Task(title=title, description=description, due_date=due_date,
                            notification_time=notify_dt,status=status, user_id=current_user.id)
            db.session.add(new_task)
            db.session.commit()
            
            
            if not current_user.line_user_id and notify_dt:
                flash("Your work has been saved, but you haven't \"connected to LINE\" yet, so the system won't notify you.", 'warning')
            else:
                flash('Add task successfully!', 'success')
                
            return redirect(url_for('index', year=due_date.year, month=due_date.month))
        except Exception as e:
            flash(f'Error: {e}', 'danger')

    pre_date = request.args.get('date', date.today().strftime('%Y-%m-%d'))
    return render_template('add_task.html', pre_date=pre_date)


@app.route('/toggle_status/<int:task_id>')
@login_required
def toggle_status(task_id):
    task = Task.query.filter_by(id=task_id, user_id=current_user.id).first_or_404()

    task.is_done = not task.is_done

    if task.status != 'General':
        task.status = 'Completed' if task.is_done else 'Pending'

    db.session.commit()

    return redirect(url_for(
        'index',
        year=task.due_date.year,
        month=task.due_date.month,
        selected_date=task.due_date.date()
    ))


@app.route('/edit_task/<int:task_id>', methods=['GET', 'POST'])
@login_required
def edit_task(task_id):
    task = Task.query.filter_by(id=task_id, user_id=current_user.id).first_or_404()
    if request.method == 'POST':
        task.title = request.form['title']
        task.description = request.form.get('description')
        new_status = request.form.get('status')
        if new_status:
            task.status = new_status

        
        due_date_str = request.form['due_date']
        task.due_date = datetime.strptime(due_date_str, '%Y-%m-%d')
        
        notify_str = request.form.get('notification_time')
        if notify_str:
            new_dt = datetime.strptime(notify_str, '%Y-%m-%dT%H:%M')
            if task.notification_time != new_dt:
                task.notification_time = new_dt
                task.notification_sent = False
        else:
            task.notification_time = None
        
        db.session.commit()
        flash('Successfully fixed!', 'success')
        return redirect(url_for('index', year=task.due_date.year, month=task.due_date.month, selected_date=task.due_date.date()))
        
    return render_template('edit_task.html', task=task)

@app.route('/delete_task/<int:task_id>')
@login_required
def delete_task(task_id):
    task = Task.query.filter_by(id=task_id, user_id=current_user.id).first_or_404()
    year, month = task.due_date.year, task.due_date.month
    target_date = task.due_date.date()
    
    db.session.delete(task)
    db.session.commit()
    flash('Successfully deleted!', 'success')
    
    return redirect(url_for('index', year=year, month=month, selected_date=target_date))

@app.route('/quick_add', methods=['POST'])
@login_required
def quick_add():
    title = request.form.get('title')
    
    due_date_str = request.form.get('due_date')
    if due_date_str:
        try:
            target_date = datetime.strptime(due_date_str, '%Y-%m-%d').date()
            due_date = datetime.combine(target_date, datetime.now().time())
        except ValueError:
            due_date = datetime.now()
    else:
        due_date = datetime.now()

    if title:
        new_task = Task(title=title, 
                        due_date=due_date,
                        status='General', 
                        user_id=current_user.id)
        db.session.add(new_task)
        db.session.commit()
        flash('Task added to list!', 'success')
    return redirect(url_for('index', selected_date=due_date.date()))


if __name__ == '__main__':
    app.run(debug=True)