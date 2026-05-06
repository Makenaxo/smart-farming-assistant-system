from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import date
import mysql.connector
import requests

app = Flask(__name__)
app.secret_key = 'secretkey123'
API_KEY = "e9db2a62e7be4b5e2fc8989aafdac43a"


#databse connection
def get_db_connection():
    try:
        conn = mysql.connector.connect(
            host="localhost",
            user="root",
            password="",
            database="smartfarming_db",
            connection_timeout=10
        )
        return conn
    except mysql.connector.Error as err:
        print(f"⚠️ Database connection failed: {err}")
        return None


#gamification
def award_points(user_id, points, action):
    conn = get_db_connection()
    if conn is None:
        return

    cur = conn.cursor(dictionary=True)

    # Check if user already has a points record
    cur.execute("SELECT * FROM user_points WHERE user_id=%s", (user_id,))
    row = cur.fetchone()

    if row:
        new_total = row['points'] + points
        cur.execute("UPDATE user_points SET points=%s WHERE user_id=%s", (new_total, user_id))
    else:
        new_total = points
        cur.execute("INSERT INTO user_points (user_id, points) VALUES (%s, %s)", (user_id, points))

    # Log action
    cur.execute(
        "INSERT INTO activity_log (user_id, action, points) VALUES (%s, %s, %s)",
        (user_id, action, points)
    )

    conn.commit()
    cur.close()
    conn.close()


def update_gamification(user_id):
    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)

    # Get user stats
    cur.execute("SELECT points, level FROM user_points WHERE user_id=%s", (user_id,))
    stats = cur.fetchone()

    if not stats:
        cur.execute(
            "INSERT INTO user_points (user_id, points, level) VALUES (%s, %s, %s)",
            (user_id, 0, 1)
        )
        conn.commit()
        stats = {'points': 0, 'level': 1}

    points = stats['points']
    level = stats['level']

    # LEVEL UP RULE: every 20 points
    while points >= level * 20:
        level += 1

    # Update level in DB
    cur.execute("UPDATE user_points SET level=%s WHERE user_id=%s", (level, user_id))
    conn.commit()

    cur.close()
    conn.close()


#routes
@app.route('/')
def index():
    conn = get_db_connection()
    reviews = []

    if conn:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM reviews ORDER BY created_at DESC LIMIT 5")
        reviews = cursor.fetchall()
        cursor.close()
        conn.close()

    return render_template('index.html', title='Home', reviews=reviews)


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        name = request.form['name']
        email = request.form['email']
        password = request.form['password']
        hashed_password = generate_password_hash(password)

        conn = get_db_connection()
        if conn is None:
            flash("Database connection failed. Please try again later.")
            return redirect(url_for('register'))

        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "INSERT INTO users (name, email, password) VALUES (%s, %s, %s)",
            (name, email, hashed_password)
        )
        conn.commit()
        cursor.close()
        conn.close()

        flash("Registration successful! Please log in.")
        return redirect(url_for('login'))

    return render_template('register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']

        conn = get_db_connection()
        if conn is None:
            flash("Database connection failed. Please try again.")
            return redirect(url_for('login'))

        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM users WHERE email=%s", (email,))
        user = cursor.fetchone()
        cursor.close()
        conn.close()

        if user and check_password_hash(user['password'], password):
            session['user_id'] = user['id']
            session['name'] = user['name']
            return redirect(url_for('dashboard'))
        else:
            flash("Invalid email or password")

    return render_template('login.html')

#reviews
@app.route('/add_review', methods=['POST'])
def add_review():
    if 'user_id' not in session:
        flash("Please log in to leave a review.")
        return redirect(url_for('login'))

    user_id = session['user_id']
    name = session['name']
    review_text = request.form['review']

    conn = get_db_connection()
    if conn is None:
        flash("Database connection failed.")
        return redirect(url_for('index'))

    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        "INSERT INTO reviews (user_id, name, review) VALUES (%s, %s, %s)",
        (user_id, name, review_text)
    )
    conn.commit()
    cursor.close()
    conn.close()

    flash("Your review has been posted! 🌟")
    return redirect(url_for('index'))


@app.route('/delete_review/<int:review_id>', methods=['POST'])
def delete_review(review_id):
    if 'user_id' not in session:
        flash("Please log in first.")
        return redirect(url_for('login'))

    user_id = session['user_id']

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("DELETE FROM reviews WHERE id=%s AND user_id=%s", (review_id, user_id))
    conn.commit()

    cursor.close()
    conn.close()

    flash("Review deleted successfully.")
    return redirect(url_for('index'))

#dashboard+levels
@app.route('/dashboard')
def dashboard():
    if 'name' not in session:
        flash("Please log in first")
        return redirect(url_for('login'))

    user_id = session['user_id']

    # Update level based on points
    update_gamification(user_id)

    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)

    cur.execute("SELECT points, level FROM user_points WHERE user_id=%s", (user_id,))
    stats = cur.fetchone() or {'points': 0, 'level': 1}

    cur.close()
    conn.close()

    return render_template(
        'dashboard.html',
        name=session['name'],
        points=stats['points'],
        level=stats['level']
    )

#crop guides
@app.route('/crop_guides', methods=['GET', 'POST'])
def crop_guides():
    if 'user_id' not in session:
        flash("Please log in first.")
        return redirect(url_for('login'))

    user_id = session['user_id']
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    if request.method == 'POST':
        crop_name = request.form['crop_name']
        description = request.form['description']
        image_url = request.form['image_url']

        cursor.execute(
            "INSERT INTO crop_guides (user_id, crop_name, description, image_url) VALUES (%s, %s, %s, %s)",
            (user_id, crop_name, description, image_url)
        )
        conn.commit()

        flash("Crop guide added successfully!")
        cursor.close()
        conn.close()

        return redirect(url_for('crop_guides'))

    cursor.execute("SELECT * FROM crop_guides WHERE user_id=%s", (user_id,))
    guides = cursor.fetchall()

    award_points(user_id, 2, "view_crop_guides")

    cursor.close()
    conn.close()

    return render_template('crop_guides.html', guides=guides, title='Crop Guides')


@app.route('/delete_crop/<int:id>', methods=['POST'])
def delete_crop(id):
    if 'user_id' not in session:
        flash("Please log in first.")
        return redirect(url_for('login'))

    user_id = session['user_id']
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("DELETE FROM crop_guides WHERE id=%s AND user_id=%s", (id, user_id))
    conn.commit()

    cursor.close()
    conn.close()

    flash("Crop guide deleted successfully!")
    return redirect(url_for('crop_guides'))

#weather
@app.route('/weather', methods=['GET', 'POST'])
def weather():
    weather_data = None

    if request.method == 'POST':
        city = request.form.get('city')
        base_url = "http://api.openweathermap.org/data/2.5/weather"
        params = {'q': city, 'appid': API_KEY, 'units': 'metric'}

        response = requests.get(base_url, params=params)
        data = response.json()

        if data.get('cod') == 200:
            weather_data = {
                'city': data['name'],
                'country': data['sys']['country'],
                'temp': round(data['main']['temp']),
                'description': data['weather'][0]['description'],
                'icon': data['weather'][0]['icon'],
                'humidity': data['main']['humidity'],
                'pressure': data['main']['pressure'],
                'wind': data['wind']['speed']
            }

            if 'user_id' in session:
                award_points(session['user_id'], 1, "check_weather")

        else:
            flash("City not found. Please try again.")

    return render_template('weather.html', title="Weather Updates", weather=weather_data)

#reminders
@app.route('/reminders', methods=['GET', 'POST'])
def reminders():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    user_id = session['user_id']
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    if request.method == 'POST':
        title = request.form['title']
        description = request.form['description']
        reminder_date = request.form['reminder_date']

        cursor.execute(
            "INSERT INTO reminders (user_id, title, description, reminder_date) VALUES (%s, %s, %s, %s)",
            (user_id, title, description, reminder_date)
        )
        conn.commit()

        award_points(user_id, 5, "add_reminder")

        flash("Reminder added successfully! (+5 points)")
        cursor.close()
        conn.close()

        return redirect(url_for('reminders'))

    cursor.execute("SELECT * FROM reminders WHERE user_id=%s ORDER BY reminder_date ASC", (user_id,))
    reminders = cursor.fetchall()

    cursor.close()
    conn.close()

    today = date.today()
    for reminder in reminders:
        if reminder['reminder_date'] < today:
            reminder['status'] = 'overdue'
        elif reminder['reminder_date'] == today:
            reminder['status'] = 'today'
        else:
            reminder['status'] = 'upcoming'

    return render_template('reminders.html', title='Reminders', reminders=reminders)


@app.route('/delete_reminder/<int:id>', methods=['POST'])
def delete_reminder(id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("DELETE FROM reminders WHERE id=%s", (id,))
    conn.commit()

    cursor.close()
    conn.close()

    flash("Reminder deleted successfully!")
    return redirect(url_for('reminders'))


#farm map
@app.route('/farm_map')
def farm_map():
    return render_template('farm_map.html', title="My Farm Map")

#logout
@app.route('/logout')
def logout():
    session.clear()
    flash("Logged out successfully.")
    return redirect(url_for('index'))


if __name__ == '__main__':
    app.run(debug=True)
