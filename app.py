from flask import Flask, render_template, request, jsonify, session, redirect, Response, send_from_directory, make_response
from datetime import datetime, timedelta
import cv2
import time
import os
import numpy as np
import pygame
import json
import pandas as pd
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import threading
from io import BytesIO
from collections import defaultdict

# ================= APP INIT =================
app = Flask(__name__, static_folder='static', template_folder='templates')
app.secret_key = "banksecure_final_2025"

# ================= CONFIGURATION =================
class Config:
    # Email Configuration (Update with your email)
    EMAIL_SENDER = "naveenkarthick004nk@gmail.com"
    EMAIL_PASSWORD = "bvvthngrilebnvmq"  # Use app password for Gmail
    EMAIL_RECEIVER = "19140025@gmail.com"
    SMTP_SERVER = "smtp.gmail.com"
    SMTP_PORT = 587
    
    # Security Settings
    MAX_UNKNOWN_ATTEMPTS = 3  # Buzzer after 3 unknown attempts
    AUTO_LOCK_SECONDS = 5     # Auto lock door after 5 seconds
    ALERT_COOLDOWN = 10       # Seconds between email alerts
    UNKNOWN_CHECK_INTERVAL = 5  # Check unknown person every 5 seconds
    
config = Config()

# ================= GLOBAL VARIABLES =================
camera = None
latest_frame = None
latest_face_result = None
door_status = "LOCKED"
face_count = 0
access_history = []
alerts = []
unknown_attempts = defaultdict(lambda: {"count": 0, "last_seen": 0, "emotion": "NEUTRAL"})  # Track unknown person attempts
last_email_alert = 0   # Prevent email spam
audio_playing = False
system_start_time = datetime.now()
manual_buzzer_active = False  # Track manual buzzer state
dashboard_notifications = []  # Store notifications for dashboard

# ================= AUDIO SETUP =================
try:
    pygame.mixer.init()
    AUDIO_READY = True
    print("[✓] Audio system ready")
except:
    AUDIO_READY = False
    print("[!] Audio not available")

# ================= EMAIL FUNCTION =================
def send_email_alert(subject, message):
    """Send email alert for security events"""
    global last_email_alert
    
    current_time = time.time()
    if current_time - last_email_alert < config.ALERT_COOLDOWN:
        print(f"[EMAIL] Cooldown active, skipping alert")
        return False
    
    try:
        # Create email message
        msg = MIMEMultipart()
        msg['From'] = config.EMAIL_SENDER
        msg['To'] = config.EMAIL_RECEIVER
        msg['Subject'] = f"BankSecure Alert: {subject}"
        
        # Email body
        body = f"""
        BankSecure Security Alert
        {'='*40}
        
        Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
        
        Alert Details:
        {message}
        
        {'='*40}
        This is an automated security alert from BankSecure System.
        """
        
        msg.attach(MIMEText(body, 'plain'))
        
        # Send email
        server = smtplib.SMTP(config.SMTP_SERVER, config.SMTP_PORT)
        server.starttls()
        server.login(config.EMAIL_SENDER, config.EMAIL_PASSWORD)
        server.send_message(msg)
        server.quit()
        
        last_email_alert = current_time
        print(f"[EMAIL] Alert sent: {subject}")
        
        # Add notification to dashboard
        add_notification(f"Email Alert Sent: {subject}", "email")
        
        return True
        
    except Exception as e:
        print(f"[EMAIL ERROR] {e}")
        return False

# ================= AUDIO FUNCTIONS =================
def play_buzzer():
    """Play buzzer sound for security alerts"""
    global audio_playing
    
    if not AUDIO_READY or audio_playing or manual_buzzer_active:
        return
    
    try:
        audio_playing = True
        # Try to play buzzer.mp3 from static folder
        buzzer_path = "static/buzzer.mp3"
        if os.path.exists(buzzer_path):
            pygame.mixer.music.load(buzzer_path)
            pygame.mixer.music.play()
            print("[BUZZER] Playing security alert sound")
        else:
            # Fallback to system beep
            import winsound
            for _ in range(3):  # Play 3 beeps
                winsound.Beep(1000, 300)
                time.sleep(0.1)
    except Exception as e:
        print(f"[BUZZER ERROR] {e}")
    finally:
        # Reset audio playing flag after sound completes
        threading.Timer(3.0, reset_audio).start()

def play_manual_buzzer(duration=5):
    """Play buzzer manually for a specific duration"""
    global manual_buzzer_active, audio_playing
    
    if not AUDIO_READY or audio_playing:
        return
    
    try:
        manual_buzzer_active = True
        audio_playing = True
        
        # Log the manual buzzer activation
        log_alert("MANUAL_BUZZER", "Manual buzzer activated by admin", "MEDIUM")
        add_notification("Manual Buzzer Activated", "buzzer")
        
        # Try to play buzzer.mp3 from static folder
        buzzer_path = "static/buzzer.mp3"
        if os.path.exists(buzzer_path):
            pygame.mixer.music.load(buzzer_path)
            pygame.mixer.music.play()
            print(f"[MANUAL BUZZER] Activated for {duration} seconds")
        else:
            # Fallback to continuous beeping
            import winsound
            def continuous_beep():
                for i in range(duration * 2):  # Beep every 0.5 seconds
                    if manual_buzzer_active:
                        winsound.Beep(800, 400)
                        time.sleep(0.6)
                    else:
                        break
            
            threading.Thread(target=continuous_beep, daemon=True).start()
        
        # Stop buzzer after duration
        threading.Timer(duration, stop_manual_buzzer).start()
        
    except Exception as e:
        print(f"[MANUAL BUZZER ERROR] {e}")
        manual_buzzer_active = False
        audio_playing = False

def stop_manual_buzzer():
    """Stop manual buzzer"""
    global manual_buzzer_active, audio_playing
    
    if manual_buzzer_active:
        manual_buzzer_active = False
        if pygame.mixer.music.get_busy():
            pygame.mixer.music.stop()
        print("[MANUAL BUZZER] Stopped")
        add_notification("Manual Buzzer Stopped", "buzzer")
    
    # Reset audio flag
    audio_playing = False

def reset_audio():
    """Reset audio playing flag (for automatic buzzer)"""
    global audio_playing
    if not manual_buzzer_active:  # Only reset if manual buzzer isn't active
        audio_playing = False

# ================= NOTIFICATION FUNCTIONS =================
def add_notification(message, notification_type="info"):
    """Add notification to dashboard"""
    current_time = datetime.now()
    notification = {
        "id": len(dashboard_notifications) + 1,
        "message": message,
        "type": notification_type,
        "time": current_time.strftime("%H:%M:%S"),
        "date": current_time.strftime("%Y-%m-%d"),
        "timestamp": current_time.isoformat(),
        "read": False
    }
    dashboard_notifications.append(notification)
    
    # Keep only last 20 notifications
    if len(dashboard_notifications) > 20:
        dashboard_notifications.pop(0)
    
    return notification

def mark_notification_read(notification_id):
    """Mark a notification as read"""
    for notification in dashboard_notifications:
        if notification["id"] == notification_id:
            notification["read"] = True
            return True
    return False

# ================= FACE DETECTION SETUP =================
print("[1/4] Setting up face detection...")
if not os.path.exists("haarcascade_frontalface_default.xml"):
    print("   Downloading face detection model...")
    try:
        import urllib.request
        urllib.request.urlretrieve(
            "https://raw.githubusercontent.com/opencv/opencv/master/data/haarcascades/haarcascade_frontalface_default.xml",
            "haarcascade_frontalface_default.xml"
        )
        print("   [✓] Model downloaded")
    except:
        print("   [!] Could not download model")

try:
    face_cascade = cv2.CascadeClassifier("haarcascade_frontalface_default.xml")
    print("   [✓] Face detection ready")
except:
    print("   [!] Face detection failed")
    face_cascade = None

# ================= CAMERA SETUP =================
print("[2/4] Initializing camera...")
def init_camera():
    global camera
    try:
        # Try different camera indices
        for i in range(3):
            camera = cv2.VideoCapture(i)
            if camera.isOpened():
                # Set camera properties
                camera.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
                camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
                camera.set(cv2.CAP_PROP_FPS, 30)
                print(f"   [✓] Camera {i} connected (640x480 @ 30fps)")
                return True
            camera.release()
        print("   [!] No camera found")
        return False
    except Exception as e:
        print(f"   [!] Camera error: {e}")
        return False

CAMERA_READY = init_camera()

# ================= HELPER FUNCTIONS =================
def detect_emotion(face_image):
    """Simple emotion detection based on brightness and features"""
    if face_image.size == 0:
        return "NEUTRAL"
    
    brightness = np.mean(face_image)
    
    # More sophisticated emotion detection
    if brightness < 70:
        return "ANGRY"
    elif brightness > 180:
        return "HAPPY"
    elif brightness < 90:
        return "SAD"
    elif brightness > 160:
        return "SURPRISED"
    else:
        return "NEUTRAL"

def is_abnormal_emotion(emotion):
    """Check if emotion is abnormal/not allowed for access"""
    abnormal_emotions = ["ANGRY", "SAD", "SURPRISED"]
    return emotion in abnormal_emotions

def get_statistics():
    """Get system statistics"""
    total_access = len([h for h in access_history if h.get("status") == "GRANTED"])
    total_denied = len([h for h in access_history if h.get("status") == "DENIED"])
    total_alerts = len(alerts)
    
    # Today's stats
    today = datetime.now().strftime("%Y-%m-%d")
    today_access = [h for h in access_history if h.get("date", "").startswith(today)]
    today_alerts = [a for a in alerts if a.get("date", "").startswith(today)]
    
    # Unknown attempts count
    unknown_total = sum(data["count"] for data in unknown_attempts.values())
    unique_unknown = len(unknown_attempts)
    
    # Get active unknown persons (seen in last 30 seconds)
    current_time = time.time()
    active_unknown = sum(1 for data in unknown_attempts.values() 
                        if current_time - data["last_seen"] < 30)
    
    # Unread notifications
    unread_notifications = sum(1 for n in dashboard_notifications if not n["read"])
    
    return {
        "total_access": total_access,
        "total_denied": total_denied,
        "total_alerts": total_alerts,
        "today_access": len([h for h in today_access if h.get("status") == "GRANTED"]),
        "today_denied": len([h for h in today_access if h.get("status") == "DENIED"]),
        "today_alerts": len(today_alerts),
        "face_count": face_count,
        "unknown_attempts": unknown_total,
        "unique_unknown_persons": unique_unknown,
        "active_unknown_persons": active_unknown,
        "unread_notifications": unread_notifications,
        "system_uptime": str(datetime.now() - system_start_time).split('.')[0]
    }

def log_access(person_id, emotion, status, details=""):
    """Log access attempt to history"""
    current_time = datetime.now()
    access_record = {
        "date": current_time.strftime("%Y-%m-%d"),
        "time": current_time.strftime("%H:%M:%S"),
        "person_id": person_id,
        "emotion": emotion,
        "status": status,
        "details": details,
        "timestamp": current_time.isoformat()
    }
    access_history.append(access_record)
    return access_record

def log_alert(alert_type, message, priority="MEDIUM"):
    """Log security alert"""
    current_time = datetime.now()
    alert_record = {
        "date": current_time.strftime("%Y-%m-%d"),
        "time": current_time.strftime("%H:%M:%S"),
        "type": alert_type,
        "message": message,
        "priority": priority,
        "timestamp": current_time.isoformat()
    }
    alerts.append(alert_record)
    return alert_record

def add_initial_test_data():
    """Add initial test data on startup (without session check)"""
    print("   Adding initial test data...")
    
    test_records = [
        {
            "person_id": "EMP101",
            "emotion": "NEUTRAL",
            "status": "GRANTED",
            "details": "Initial test data - System startup"
        },
        {
            "person_id": "UNKNOWN_001",
            "emotion": "ANGRY",
            "status": "DENIED",
            "details": "Initial test data - Security test"
        },
        {
            "person_id": "EMP102",
            "emotion": "HAPPY",
            "status": "GRANTED",
            "details": "Initial test data - Employee access"
        },
        {
            "person_id": "EMP103",
            "emotion": "ANGRY",
            "status": "DENIED",
            "details": "Test - Abnormal emotion detected"
        }
    ]
    
    for record in test_records:
        log_access(record["person_id"], record["emotion"], 
                  record["status"], record["details"])
    
    # Add test alerts
    log_alert("SYSTEM", "BankSecure System started successfully", "LOW")
    log_alert("INFO", "Initial test data loaded", "LOW")
    
    # Add test notifications
    add_notification("System Started Successfully", "system")
    add_notification("Test Notification: Abnormal emotion detected for EMP103", "alert")
    
    print(f"   [✓] Added {len(test_records)} initial records")

# ================= VIDEO STREAM GENERATOR =================
def generate_frames():
    """Generate live video stream with face detection"""
    global latest_frame, latest_face_result, door_status, face_count, unknown_attempts
    
    print("[3/4] Starting video stream...")
    last_unknown_check = {}
    
    while True:
        try:
            # Create frame
            if CAMERA_READY and camera and camera.isOpened():
                ret, frame = camera.read()
                if ret:
                    frame = cv2.flip(frame, 1)  # Mirror effect
                    latest_frame = frame
                    
                    # Perform face detection
                    if face_cascade:
                        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                        faces = face_cascade.detectMultiScale(gray, 1.1, 5, minSize=(50, 50))
                        face_count = len(faces)
                        
                        if len(faces) > 0:
                            for (x, y, w, h) in faces:
                                # Extract face region
                                face_roi = gray[y:y+h, x:x+w]
                                
                                # Detect emotion
                                emotion = detect_emotion(face_roi)
                                current_time = time.time()
                                
                                # Determine if known person (based on face size and clarity)
                                # Larger, clearer faces are considered known employees
                                known_person = w > 100 and h > 100 and emotion == "NEUTRAL"
                                
                                # =========== ACCESS CONTROL LOGIC ===========
                                if known_person:
                                    # Known person logic
                                    if w > 140 and h > 140:  # Very close = EMP101
                                        person_id = "EMP101"
                                    elif w > 120 and h > 120:  # Close = EMP102
                                        person_id = "EMP102"
                                    else:  # Medium distance = EMP103
                                        person_id = "EMP103"
                                    
                                    # Check emotion for access
                                    if emotion == "NEUTRAL":
                                        # NEUTRAL EMOTION: GRANT ACCESS
                                        if door_status != "OPEN":
                                            door_status = "OPEN"
                                            
                                            # Log access
                                            log_access(person_id, emotion, "GRANTED", 
                                                      f"Employee {person_id} access granted - Neutral emotion")
                                            
                                            # Log success alert
                                            log_alert("ACCESS_GRANTED", 
                                                     f"Access granted to employee {person_id} - Neutral emotion", 
                                                     "LOW")
                                            
                                            # Add notification
                                            add_notification(f"Access Granted: Employee {person_id} - Neutral Emotion", "access")
                                            
                                            print(f"[ACCESS] Granted to {person_id} - Neutral emotion")
                                            
                                            # Auto-lock after configured seconds
                                            def auto_lock():
                                                time.sleep(config.AUTO_LOCK_SECONDS)
                                                global door_status
                                                door_status = "LOCKED"
                                                add_notification(f"Door Auto-Locked after {config.AUTO_LOCK_SECONDS} seconds", "system")
                                            
                                            threading.Thread(target=auto_lock, daemon=True).start()
                                    else:
                                        # ABNORMAL EMOTION: DENY ACCESS + EMAIL ALERT
                                        if door_status == "OPEN":
                                            door_status = "LOCKED"
                                        
                                        # Log denied attempt
                                        log_access(person_id, emotion, "DENIED", 
                                                  f"Access denied - Abnormal emotion: {emotion}")
                                        
                                        # Log security alert
                                        alert_msg = f"Known person {person_id} detected with abnormal emotion: {emotion}"
                                        log_alert("ABNORMAL_EMOTION", alert_msg, "HIGH")
                                        
                                        # Add notification
                                        add_notification(f"Alert: {person_id} has abnormal emotion ({emotion})", "alert")
                                        
                                        # Send email alert for abnormal emotion
                                        email_subject = f"Abnormal Emotion Detected - {person_id}"
                                        email_message = f"""
                                        Security Alert - Abnormal Emotion Detected
                                        
                                        Employee ID: {person_id}
                                        Detected Emotion: {emotion}
                                        Time: {datetime.now().strftime('%H:%M:%S')}
                                        Location: Main Entrance Camera
                                        
                                        Action Taken: Access denied due to abnormal emotion.
                                        Recommended Action: Check on employee well-being.
                                        """
                                        send_email_alert(email_subject, email_message)
                                        
                                        print(f"[ALERT] {person_id} - Abnormal emotion: {emotion}")
                                    
                                    # Store latest result
                                    latest_face_result = {
                                        "id": person_id,
                                        "emotion": emotion,
                                        "known": True,
                                        "confidence": min(100, int((w * h) / 400)),
                                        "timestamp": datetime.now().strftime("%H:%M:%S")
                                    }
                                    
                                else:
                                    # UNKNOWN PERSON LOGIC
                                    # Generate unique unknown person ID based on face characteristics
                                    face_hash = abs(hash(f"{x}{y}{w}{h}") % 10000)
                                    person_id = f"UNKNOWN_{face_hash:04d}"
                                    
                                    # Store latest result
                                    latest_face_result = {
                                        "id": person_id,
                                        "emotion": emotion,
                                        "known": False,
                                        "confidence": min(100, int((w * h) / 400)),
                                        "timestamp": datetime.now().strftime("%H:%M:%S")
                                    }
                                    
                                    # Check if we should count this attempt (once every 5 seconds per person)
                                    should_count_attempt = False
                                    
                                    if person_id not in last_unknown_check:
                                        # First time seeing this person
                                        should_count_attempt = True
                                        last_unknown_check[person_id] = current_time
                                    elif current_time - last_unknown_check[person_id] >= config.UNKNOWN_CHECK_INTERVAL:
                                        # It's been at least 5 seconds since last check for this person
                                        should_count_attempt = True
                                        last_unknown_check[person_id] = current_time
                                    
                                    if should_count_attempt:
                                        # Increment attempt count for this unknown person
                                        unknown_attempts[person_id]["count"] += 1
                                        unknown_attempts[person_id]["last_seen"] = current_time
                                        unknown_attempts[person_id]["emotion"] = emotion
                                        
                                        # Log denied attempt
                                        log_access(person_id, emotion, "DENIED", 
                                                  f"Access denied - Unknown person (Attempt #{unknown_attempts[person_id]['count']})")
                                        
                                        # Log security alert
                                        alert_msg = f"Unknown person {person_id} detected - Attempt #{unknown_attempts[person_id]['count']}"
                                        log_alert("UNKNOWN_PERSON", alert_msg, "HIGH")
                                        
                                        # Add notification
                                        add_notification(f"Unknown Person Detected: {person_id} - Attempt #{unknown_attempts[person_id]['count']}", "security")
                                        
                                        print(f"[UNKNOWN] {person_id} - Attempt #{unknown_attempts[person_id]['count']}")
                                        
                                        # Check if this unknown person has exceeded attempt limit
                                        if unknown_attempts[person_id]["count"] >= config.MAX_UNKNOWN_ATTEMPTS:
                                            # PLAY BUZZER for repeated unknown attempts
                                            if not manual_buzzer_active:
                                                play_buzzer()
                                            
                                            # Send email alert for security breach
                                            email_subject = "Repeated Unknown Person Detected"
                                            email_message = f"""
                                            Security Alert - Repeated Unknown Person
                                            
                                            Person ID: {person_id}
                                            Attempts: {unknown_attempts[person_id]["count"]}
                                            Emotion: {emotion}
                                            Time: {datetime.now().strftime('%H:%M:%S')}
                                            Location: Main Entrance Camera
                                            
                                            Action Required: Investigate immediately.
                                            Security Action: Buzzer activated.
                                            """
                                            send_email_alert(email_subject, email_message)
                                            
                                            # Add high priority notification
                                            add_notification(f"CRITICAL: Unknown person {person_id} triggered buzzer ({unknown_attempts[person_id]['count']} attempts)", "critical")
                                    
                                    # Keep door locked for unknown persons
                                    if door_status == "OPEN":
                                        door_status = "LOCKED"
                                
                                # Draw face rectangle and info
                                color = (0, 255, 0) if known_person else (0, 0, 255)
                                cv2.rectangle(frame, (x, y), (x+w, y+h), color, 2)
                                
                                # Display info above face
                                info_text = f"{person_id} | {emotion}"
                                cv2.putText(frame, info_text, (x, y-10),
                                          cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
                                
                                # Show attempt count for unknown persons
                                if not known_person and person_id in unknown_attempts:
                                    count_text = f"Attempts: {unknown_attempts[person_id]['count']}"
                                    cv2.putText(frame, count_text, (x, y+h+20),
                                              cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 2)
                        else:
                            latest_face_result = None
                else:
                    # Camera error - create placeholder
                    frame = np.zeros((480, 640, 3), dtype=np.uint8)
                    cv2.putText(frame, "CAMERA ERROR", (200, 240),
                              cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
            else:
                # No camera - create placeholder
                frame = np.zeros((480, 640, 3), dtype=np.uint8)
                cv2.putText(frame, "CAMERA NOT CONNECTED", (150, 240),
                          cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
            
            # Add system info overlay
            door_color = (0, 255, 0) if door_status == "OPEN" else (0, 0, 255)
            cv2.putText(frame, f"DOOR: {door_status}", (20, 40),
                      cv2.FONT_HERSHEY_SIMPLEX, 0.8, door_color, 2)
            
            cv2.putText(frame, f"FACES: {face_count}", (20, 80),
                      cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
            
            # Add unknown attempts counter
            unknown_total = sum(data["count"] for data in unknown_attempts.values())
            if unknown_total > 0:
                cv2.putText(frame, f"UNKNOWN: {unknown_total}", (20, 120),
                          cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
            
            current_time_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            cv2.putText(frame, current_time_str, (10, 470),
                      cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
            
            # Show notification if email was sent recently
            if time.time() - last_email_alert < 5:
                cv2.putText(frame, "EMAIL ALERT SENT", (200, 400),
                          cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
            
            # Add border
            cv2.rectangle(frame, (0, 0), (639, 479), (100, 100, 255), 2)
            
            # Encode frame
            ret, buffer = cv2.imencode('.jpg', frame, [
                cv2.IMWRITE_JPEG_QUALITY, 80,
                cv2.IMWRITE_JPEG_OPTIMIZE, 1
            ])
            
            if ret:
                yield (b'--frame\r\n'
                       b'Content-Type: image/jpeg\r\n\r\n' + 
                       buffer.tobytes() + b'\r\n')
            else:
                time.sleep(0.1)
                
        except Exception as e:
            print(f"[STREAM ERROR] {e}")
            time.sleep(0.1)

print("[4/4] System ready!")

# ================= FLASK ROUTES =================

@app.route("/", methods=["GET", "POST"])
def index():
    """Main page with login and dashboard combined"""
    # If already logged in, show dashboard
    if "logged_in" in session:
        return show_dashboard()
    
    # If POST request (login attempt)
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()
        
        if username == "admin" and password == "admin123":
            session["logged_in"] = True
            session["username"] = username
            return show_dashboard()
        
        # Login failed
        return render_template("combined.html", 
                             login_error="Invalid username or password",
                             show_login=True)
    
    # GET request - show login page
    return render_template("combined.html", show_login=True)

def show_dashboard():
    """Show dashboard page (called from index when logged in)"""
    stats = get_statistics()
    
    # Get recent data (last 10 entries)
    recent_access = access_history[-10:][::-1] if access_history else []
    recent_alerts = alerts[-10:][::-1] if alerts else []
    recent_notifications = dashboard_notifications[-10:][::-1] if dashboard_notifications else []
    
    # Get unknown person details
    unknown_total = sum(data["count"] for data in unknown_attempts.values())
    unique_unknown = len(unknown_attempts)
    
    # Get persons who triggered buzzer
    buzzer_triggered = [person_id for person_id, data in unknown_attempts.items() 
                       if data["count"] >= config.MAX_UNKNOWN_ATTEMPTS]
    
    return render_template("combined.html",
                         show_dashboard=True,
                         username=session.get("username", "Admin"),
                         door_status=door_status,
                         current_person=latest_face_result["id"] if latest_face_result else "None",
                         current_emotion=latest_face_result["emotion"] if latest_face_result else "None",
                         is_known=latest_face_result["known"] if latest_face_result else False,
                         face_count=face_count,
                         stats=stats,
                         recent_access=recent_access,
                         recent_alerts=recent_alerts,
                         recent_notifications=recent_notifications,
                         camera_status="Connected" if CAMERA_READY else "Disconnected",
                         unknown_attempts=unknown_total,
                         unique_unknown_persons=unique_unknown,
                         manual_buzzer_active=manual_buzzer_active,
                         buzzer_triggered=buzzer_triggered,
                         max_unknown_attempts=config.MAX_UNKNOWN_ATTEMPTS)

@app.route("/logout")
def logout():
    """Logout user"""
    session.clear()
    return redirect("/")

@app.route("/video_feed")
def video_feed():
    """Live video stream endpoint"""
    return Response(
        generate_frames(),
        mimetype="multipart/x-mixed-replace; boundary=frame",
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Pragma": "no-cache",
            "Expires": "0"
        }
    )

@app.route("/api/system_status")
def system_status():
    """API endpoint for system status"""
    return jsonify({
        "success": True,
        "camera": "connected" if CAMERA_READY else "disconnected",
        "door": door_status,
        "face_detection": "active" if face_cascade else "inactive",
        "audio": "ready" if AUDIO_READY else "unavailable",
        "faces_detected": face_count,
        "unknown_attempts": sum(data["count"] for data in unknown_attempts.values()),
        "unique_unknown_persons": len(unknown_attempts),
        "manual_buzzer_active": manual_buzzer_active,
        "unread_notifications": sum(1 for n in dashboard_notifications if not n["read"]),
        "uptime": str(datetime.now() - system_start_time).split('.')[0]
    })

@app.route("/api/live_data")
def live_data():
    """API endpoint for live dashboard data"""
    stats = get_statistics()
    
    # Get buzzer triggered persons
    buzzer_triggered = [person_id for person_id, data in unknown_attempts.items() 
                       if data["count"] >= config.MAX_UNKNOWN_ATTEMPTS]
    
    return jsonify({
        "success": True,
        "door_status": door_status,
        "current_person": latest_face_result["id"] if latest_face_result else "None",
        "current_emotion": latest_face_result["emotion"] if latest_face_result else "None",
        "is_known": latest_face_result["known"] if latest_face_result else False,
        "face_count": face_count,
        "stats": stats,
        "unknown_attempts": sum(data["count"] for data in unknown_attempts.values()),
        "unique_unknown_persons": len(unknown_attempts),
        "manual_buzzer_active": manual_buzzer_active,
        "buzzer_triggered": buzzer_triggered,
        "email_alert_sent": time.time() - last_email_alert < 5,
        "notifications": dashboard_notifications[-5:][::-1],
        "timestamp": datetime.now().strftime("%H:%M:%S")
    })

@app.route("/api/notifications")
def get_notifications():
    """Get notifications for dashboard"""
    if "logged_in" not in session:
        return jsonify({"success": False, "message": "Not authorized"}), 401
    
    return jsonify({
        "success": True,
        "notifications": dashboard_notifications[-20:][::-1],
        "unread_count": sum(1 for n in dashboard_notifications if not n["read"])
    })

@app.route("/api/mark_notification_read/<int:notification_id>", methods=["POST"])
def mark_notification_read_route(notification_id):
    """Mark a notification as read"""
    if "logged_in" not in session:
        return jsonify({"success": False, "message": "Not authorized"}), 401
    
    success = mark_notification_read(notification_id)
    
    return jsonify({
        "success": success,
        "message": "Notification marked as read" if success else "Notification not found"
    })

@app.route("/api/clear_notifications", methods=["POST"])
def clear_notifications():
    """Clear all notifications"""
    if "logged_in" not in session:
        return jsonify({"success": False, "message": "Not authorized"}), 401
    
    global dashboard_notifications
    dashboard_notifications.clear()
    
    return jsonify({
        "success": True,
        "message": "All notifications cleared"
    })

@app.route("/api/test_buzzer")
def test_buzzer():
    """Test buzzer sound"""
    play_buzzer()
    return jsonify({
        "success": True,
        "message": "Buzzer test initiated"
    })

@app.route("/api/test_email")
def test_email():
    """Test email alert system"""
    success = send_email_alert(
        "System Test Alert",
        "This is a test email from BankSecure System to verify email functionality."
    )
    
    if success:
        return jsonify({
            "success": True,
            "message": "Test email sent successfully"
        })
    else:
        return jsonify({
            "success": False,
            "message": "Failed to send test email. Check email configuration."
        })

@app.route("/api/clear_unknown")
def clear_unknown():
    """Clear unknown attempts counter"""
    global unknown_attempts
    unknown_attempts.clear()
    
    # Add notification
    add_notification("All unknown person records cleared", "system")
    
    return jsonify({
        "success": True,
        "message": "Unknown attempts cleared"
    })

@app.route("/api/manual_buzzer", methods=["POST"])
def manual_buzzer():
    """Activate buzzer manually"""
    if "logged_in" not in session:
        return jsonify({"success": False, "message": "Not authorized"}), 401
    
    try:
        duration = int(request.json.get("duration", 5))
        
        # Limit duration to reasonable range
        duration = max(1, min(30, duration))  # 1-30 seconds
        
        # Start buzzer in a separate thread
        threading.Thread(
            target=play_manual_buzzer,
            args=(duration,),
            daemon=True
        ).start()
        
        return jsonify({
            "success": True,
            "message": f"Manual buzzer activated for {duration} seconds"
        })
        
    except Exception as e:
        return jsonify({
            "success": False,
            "message": f"Error: {str(e)}"
        }), 500

@app.route("/api/stop_buzzer")
def stop_buzzer():
    """Stop manual buzzer"""
    if "logged_in" not in session:
        return jsonify({"success": False, "message": "Not authorized"}), 401
    
    stop_manual_buzzer()
    
    return jsonify({
        "success": True,
        "message": "Buzzer stopped"
    })

@app.route("/api/get_unknown_details")
def get_unknown_details():
    """Get detailed unknown person statistics"""
    if "logged_in" not in session:
        return jsonify({"success": False, "message": "Not authorized"}), 401
    
    # Calculate total unknown entries
    total_unknown_entries = sum(data["count"] for data in unknown_attempts.values())
    
    # Get unknown persons who exceeded threshold
    exceeded_threshold = {
        person_id: data["count"]
        for person_id, data in unknown_attempts.items()
        if data["count"] >= config.MAX_UNKNOWN_ATTEMPTS
    }
    
    # Get recent unknown access attempts
    recent_unknown = [
        {
            "person_id": h.get("person_id", ""),
            "time": h.get("time", ""),
            "date": h.get("date", ""),
            "emotion": h.get("emotion", ""),
            "details": h.get("details", "")
        }
        for h in access_history
        if "UNKNOWN" in str(h.get("person_id", ""))
    ][-10:]  # Last 10 entries
    
    # Get active unknown persons (seen in last 30 seconds)
    current_time = time.time()
    active_unknown = [
        {
            "person_id": person_id,
            "attempts": data["count"],
            "last_seen": data["last_seen"],
            "time_since_seen": current_time - data["last_seen"],
            "emotion": data["emotion"]
        }
        for person_id, data in unknown_attempts.items()
        if current_time - data["last_seen"] < 30
    ]
    
    return jsonify({
        "success": True,
        "total_unknown_entries": total_unknown_entries,
        "unique_unknown_persons": len(unknown_attempts),
        "unknown_attempts": {k: v["count"] for k, v in unknown_attempts.items()},
        "exceeded_threshold": exceeded_threshold,
        "active_unknown": active_unknown,
        "max_attempts": config.MAX_UNKNOWN_ATTEMPTS,
        "check_interval": config.UNKNOWN_CHECK_INTERVAL,
        "recent_unknown": recent_unknown,
        "manual_buzzer_active": manual_buzzer_active
    })

@app.route("/export/history")
def export_history():
    """Export access history to Excel"""
    if "logged_in" not in session:
        return redirect("/")
    
    try:
        # Create DataFrame from access history
        df = pd.DataFrame(access_history)
        
        # Create Excel file in memory
        output = BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            df.to_excel(writer, sheet_name='Access History', index=False)
            
            # Get the xlsxwriter workbook and worksheet objects
            workbook = writer.book
            worksheet = writer.sheets['Access History']
            
            # Add some formatting
            header_format = workbook.add_format({
                'bold': True,
                'text_wrap': True,
                'valign': 'top',
                'fg_color': '#D7E4BC',
                'border': 1
            })
            
            # Write the column headers with the defined format
            for col_num, value in enumerate(df.columns.values):
                worksheet.write(0, col_num, value, header_format)
        
        output.seek(0)
        
        # Create response
        response = make_response(output.getvalue())
        response.headers['Content-Disposition'] = \
            f'attachment; filename=banksecure_history_{datetime.now().strftime("%Y%m%d_%H%M%S")}.xlsx'
        response.headers['Content-type'] = \
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        
        return response
        
    except Exception as e:
        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

@app.route("/export/alerts")
def export_alerts():
    """Export alerts to Excel"""
    if "logged_in" not in session:
        return redirect("/")
    
    try:
        # Create DataFrame from alerts
        df = pd.DataFrame(alerts)
        
        # Create Excel file in memory
        output = BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            df.to_excel(writer, sheet_name='Security Alerts', index=False)
            
            # Get the xlsxwriter workbook and worksheet objects
            workbook = writer.book
            worksheet = writer.sheets['Security Alerts']
            
            # Add formatting
            header_format = workbook.add_format({
                'bold': True,
                'text_wrap': True,
                'valign': 'top',
                'fg_color': '#F4B084',
                'border': 1
            })
            
            # Write the column headers with the defined format
            for col_num, value in enumerate(df.columns.values):
                worksheet.write(0, col_num, value, header_format)
        
        output.seek(0)
        
        # Create response
        response = make_response(output.getvalue())
        response.headers['Content-Disposition'] = \
            f'attachment; filename=banksecure_alerts_{datetime.now().strftime("%Y%m%d_%H%M%S")}.xlsx'
        response.headers['Content-type'] = \
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        
        return response
        
    except Exception as e:
        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

@app.route("/api/add_test_record")
def add_test_record():
    """Add test records for demonstration"""
    if "logged_in" not in session:
        return jsonify({"success": False, "message": "Not authorized"}), 401
    
    # Add some test access records
    test_records = [
        {
            "person_id": "EMP101",
            "emotion": "NEUTRAL",
            "status": "GRANTED",
            "details": "Test - Employee 101 access (Normal)"
        },
        {
            "person_id": "UNKNOWN_001",
            "emotion": "ANGRY",
            "status": "DENIED",
            "details": "Test - Unknown person with angry emotion"
        },
        {
            "person_id": "EMP102",
            "emotion": "HAPPY",
            "status": "GRANTED",
            "details": "Test - Employee 102 access (Happy)"
        },
        {
            "person_id": "EMP103",
            "emotion": "ANGRY",
            "status": "DENIED",
            "details": "Test - Employee 103 denied (Abnormal emotion)"
        }
    ]
    
    for record in test_records:
        log_access(record["person_id"], record["emotion"], 
                  record["status"], record["details"])
    
    # Add test alerts
    log_alert("TEST", "System test alert generated", "LOW")
    log_alert("SECURITY", "Test security alert", "HIGH")
    
    # Add test notifications
    add_notification("Test Notification: System test completed", "system")
    add_notification("Test Notification: Abnormal emotion test", "alert")
    
    return jsonify({
        "success": True,
        "message": f"Added {len(test_records)} test records",
        "total_records": len(access_history)
    })

@app.route("/static/<path:filename>")
def static_files(filename):
    """Serve static files"""
    return send_from_directory("static", filename)

@app.route("/test")
def test_page():
    """Test page (no login required)"""
    return '''
    <!DOCTYPE html>
    <html>
    <head>
        <title>Camera Test - BankSecure</title>
        <style>
            body {
                font-family: Arial, sans-serif;
                margin: 0;
                padding: 20px;
                background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
                color: white;
                min-height: 100vh;
            }
            .container {
                max-width: 800px;
                margin: 0 auto;
                background: rgba(255, 255, 255, 0.1);
                padding: 30px;
                border-radius: 15px;
                backdrop-filter: blur(10px);
            }
            h1 {
                text-align: center;
                margin-bottom: 20px;
            }
            .video-container {
                text-align: center;
                margin: 20px 0;
            }
            #videoFeed {
                width: 100%;
                max-width: 640px;
                height: 480px;
                border-radius: 10px;
                border: 3px solid white;
            }
            .buttons {
                display: flex;
                justify-content: center;
                gap: 15px;
                margin-top: 20px;
                flex-wrap: wrap;
            }
            button {
                padding: 12px 24px;
                background: white;
                color: #667eea;
                border: none;
                border-radius: 8px;
                font-size: 16px;
                font-weight: bold;
                cursor: pointer;
                transition: transform 0.2s;
            }
            button:hover {
                transform: translateY(-2px);
            }
            .status {
                text-align: center;
                padding: 15px;
                background: rgba(255, 255, 255, 0.2);
                border-radius: 8px;
                margin: 20px 0;
            }
        </style>
    </head>
    <body>
        <div class="container">
            <h1>🎥 Camera Test Page</h1>
            <p style="text-align: center;">Test camera without login required</p>
            
            <div class="video-container">
                <img id="videoFeed" src="/video_feed" alt="Live Camera Feed">
            </div>
            
            <div class="status" id="status">
                Camera Status: Checking...
            </div>
            
            <div class="buttons">
                <button onclick="refreshCamera()">🔄 Refresh Camera</button>
                <button onclick="window.location.href='/'">📊 Main System</button>
            </div>
        </div>
        
        <script>
        function refreshCamera() {
            const video = document.getElementById('videoFeed');
            video.src = video.src;
            document.getElementById('status').textContent = 'Camera Status: Refreshed';
        }
        
        // Auto-refresh every 30 seconds
        setInterval(refreshCamera, 30000);
        </script>
    </body>
    </html>
    '''

# ================= APPLICATION START =================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("BANK SECURE - ENHANCED SECURITY SYSTEM")
    print("=" * 60)
    print("\nFEATURES:")
    print(" ✓ Single URL for login and dashboard: http://localhost:5000/")
    print(" ✓ Live camera with face detection")
    print(" ✓ Emotion recognition (Neutral = Access, Abnormal = Alert)")
    print(" ✓ Automatic door control for known persons with neutral emotion")
    print(" ✓ Email alerts for abnormal emotions and security breaches")
    print(" ✓ Unknown person tracking (1 attempt every 5 seconds)")
    print(" ✓ Buzzer activation after 3+ unknown attempts")
    print(" ✓ Dashboard notifications for all events")
    print(" ✓ Manual buzzer control")
    print(" ✓ Excel export of history & alerts")
    print("\nEMPLOYEE IDs: EMP101, EMP102, EMP103")
    print("ABNORMAL EMOTIONS: ANGRY, SAD, SURPRISED")
    print(f"UNKNOWN CHECK INTERVAL: {config.UNKNOWN_CHECK_INTERVAL} seconds")
    print(f"MAX UNKNOWN ATTEMPTS: {config.MAX_UNKNOWN_ATTEMPTS}")
    print("\nACCESS URLS:")
    print(" 1. MAIN SYSTEM:    http://localhost:5000/")
    print(" 2. TEST PAGE:      http://localhost:5000/test")
    print(" 3. VIDEO FEED:     http://localhost:5000/video_feed")
    print("\nLOGIN: admin / admin123")
    print("=" * 60 + "\n")
    
    # Add initial test data
    add_initial_test_data()
    
    try:
        app.run(
            host="0.0.0.0",
            port=5000,
            debug=True,
            threaded=True,
            use_reloader=False
        )
    except KeyboardInterrupt:
        print("\nShutting down system...")
        if camera:
            camera.release()
        if manual_buzzer_active:
            stop_manual_buzzer()
        print("System shutdown complete.")