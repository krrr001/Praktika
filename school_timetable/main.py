from fastapi import FastAPI, Request, Form, Depends, Query, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session, joinedload
from models import Base, SchoolClass, Subject, Room, Lesson, Teacher, User
from genetic import generate_random_schedule
from datetime import date, timedelta
from passlib.context import CryptContext

# ========== БАЗА ДАННЫХ ==========
DATABASE_URL = "sqlite:///./timetable.db"
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(bind=engine)

# ========== АУТЕНТИФИКАЦИЯ ==========
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    # bcrypt работает только с байтами и ограничением 72 байта
    password_bytes = password.encode('utf-8')
    if len(password_bytes) > 72:
        password_bytes = password_bytes[:72]
    return pwd_context.hash(password_bytes)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    plain_bytes = plain_password.encode('utf-8')
    return pwd_context.verify(plain_bytes, hashed_password)


def get_current_user(request: Request, db: Session = Depends(lambda: next(get_db()))):
    user_id = request.cookies.get("user_id")
    if not user_id:
        return None
    user = db.query(User).filter(User.id == int(user_id)).first()
    return user


def require_admin(user: User = Depends(get_current_user)):
    if not user or user.role != "admin":
        raise HTTPException(status_code=403, detail="Доступ запрещён. Только для завуча.")
    return user


def require_auth(user: User = Depends(get_current_user)):
    if not user:
        raise HTTPException(status_code=403, detail="Нужно войти в систему.")
    return user


# ========== FASTAPI ==========
app = FastAPI(debug=True)
templates = Jinja2Templates(directory="templates")


# ========== НАЧАЛЬНЫЕ ДАННЫЕ ==========
def create_initial_data(db: Session):
    if db.query(SchoolClass).first() is not None:
        return

    # Классы
    for number in range(1, 12):
        for letter in ["А", "Б", "В"]:
            db.add(SchoolClass(number=number, letter=letter))
    db.commit()

    # Учителя
    teachers = [
        "Иванов И.И. (алгебра)", "Петрова А.В. (геометрия)", "Сидорова Е.М. (физика)",
        "Козлов Д.Н. (история)", "Морозова Л.К. (биология)", "Орлова Н.К. (русский язык)",
        "Васильева Е.М. (английский)", "Лебедев С.П. (литература)", "Николаева Т.С. (химия)",
        "Фёдоров А.Б. (информатика)", "Смирнова О.П. (физкультура)", "Кузнецова Р.И. (музыка)",
        "Григорьев Д.М. (ОБЖ)", "Борисова Л.А. (география)", "Тихонов К.Е. (черчение)",
        "Романова Ю.С. (обществознание)"
    ]
    for name in teachers:
        db.add(Teacher(name=name))
    db.commit()

    teacher_map = {t.name: t.id for t in db.query(Teacher).all()}

    # Кабинеты
    rooms = [
        "Кабинет 101 (математика)", "Кабинет 102 (алгебра)", "Кабинет 103 (геометрия)",
        "Кабинет 201 (физика)", "Кабинет 202 (химия)", "Кабинет 301 (биология)",
        "Кабинет 302 (география)", "Кабинет 401 (история)", "Кабинет 402 (обществознание)",
        "Кабинет 501 (русский язык)", "Кабинет 502 (литература)", "Кабинет 601 (английский)",
        "Кабинет 701 (информатика)", "Кабинет 801 (музыка)", "Спортзал №1", "Спортзал №2"
    ]
    for name in rooms:
        db.add(Room(name=name))
    db.commit()

    # Предметы
    subjects_data = [
        ("Алгебра", "Иванов И.И. (алгебра)", 4), ("Геометрия", "Петрова А.В. (геометрия)", 2),
        ("Русский язык", "Орлова Н.К. (русский язык)", 5), ("Литература", "Лебедев С.П. (литература)", 3),
        ("Физика", "Сидорова Е.М. (физика)", 3), ("Химия", "Николаева Т.С. (химия)", 2),
        ("Биология", "Морозова Л.К. (биология)", 2), ("История", "Козлов Д.Н. (история)", 2),
        ("Обществознание", "Романова Ю.С. (обществознание)", 2), ("География", "Борисова Л.А. (география)", 2),
        ("Информатика", "Фёдоров А.Б. (информатика)", 2), ("Физкультура", "Смирнова О.П. (физкультура)", 2),
        ("Музыка", "Кузнецова Р.И. (музыка)", 1), ("ОБЖ", "Григорьев Д.М. (ОБЖ)", 1),
        ("Английский", "Васильева Е.М. (английский)", 3)
    ]
    for name, teacher_name, hours in subjects_data:
        db.add(Subject(name=name, teacher_id=teacher_map[teacher_name], hours_per_week=hours))
    db.commit()


@app.on_event("startup")
def on_startup():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        create_initial_data(db)
        # Создать тестового админа
        if not db.query(User).first():
            admin = User(username="admin", password_hash=hash_password("admin123"), role="admin")
            db.add(admin)
            db.commit()
            print("✅ Создан тестовый админ: admin / admin123")
    finally:
        db.close()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ========== СТРАНИЦЫ АУТЕНТИФИКАЦИИ ==========
@app.get("/register", response_class=HTMLResponse)
def register_form(request: Request):
    return templates.TemplateResponse("register.html", {"request": request})


@app.post("/register")
def register(
        username: str = Form(...),
        password: str = Form(...),
        role: str = Form(...),
        db: Session = Depends(get_db)
):
    existing = db.query(User).filter(User.username == username).first()
    if existing:
        raise HTTPException(400, "Пользователь уже существует")
    hashed = hash_password(password)
    user = User(username=username, password_hash=hashed, role=role)
    db.add(user)
    db.commit()
    return RedirectResponse(url="/login", status_code=303)


@app.get("/login", response_class=HTMLResponse)
def login_form(request: Request):
    return templates.TemplateResponse("login.html", {"request": request})


@app.post("/login")
def login(
        username: str = Form(...),
        password: str = Form(...),
        db: Session = Depends(get_db)
):
    user = db.query(User).filter(User.username == username).first()
    if not user or not verify_password(password, user.password_hash):
        raise HTTPException(400, "Неверный логин или пароль")
    response = RedirectResponse(url="/", status_code=303)
    response.set_cookie(key="user_id", value=str(user.id))
    return response


@app.get("/logout")
def logout():
    response = RedirectResponse(url="/login", status_code=303)
    response.delete_cookie("user_id")
    return response


# ========== ОСНОВНЫЕ МАРШРУТЫ ==========
@app.get("/", response_class=HTMLResponse)
def choose_class_number(request: Request, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    numbers = list(range(1, 12))
    return templates.TemplateResponse("choose_number.html", {"request": request, "numbers": numbers, "user": user})


@app.get("/classes/{number}", response_class=HTMLResponse)
def choose_class_letter(request: Request, number: int, user: User = Depends(require_auth),
                        db: Session = Depends(get_db)):
    classes = db.query(SchoolClass).filter(SchoolClass.number == number).all()
    letters = [c.letter for c in classes]
    classes_dict = {c.letter: c.id for c in classes}
    return templates.TemplateResponse("choose_letter.html", {
        "request": request, "number": number, "letters": letters, "classes_dict": classes_dict, "user": user
    })


@app.get("/schedule", response_class=HTMLResponse)
def view_schedule(request: Request, class_id: int, week_offset: int = Query(0), user: User = Depends(require_auth),
                  db: Session = Depends(get_db)):
    school_class = db.query(SchoolClass).filter(SchoolClass.id == class_id).first()
    if not school_class:
        raise HTTPException(404, detail="Класс не найден")

    lessons = db.query(Lesson).filter(Lesson.class_id == class_id).options(
        joinedload(Lesson.subject), joinedload(Lesson.room)
    ).all()

    lessons_by_day = {i: [""] * 8 for i in range(7)}
    for l in lessons:
        lessons_by_day[l.day][l.lesson_number - 1] = f"{l.subject.name} ({l.room.name})"

    today = date.today()
    monday = today - timedelta(days=today.weekday()) + timedelta(weeks=week_offset)
    days = [monday + timedelta(days=i) for i in range(7)]

    return templates.TemplateResponse("schedule.html", {
        "request": request, "class_id": class_id, "class_name": f"{school_class.number}{school_class.letter}",
        "days": days, "lessons_week": [lessons_by_day[i] for i in range(7)], "week_offset": week_offset, "user": user
    })


@app.get("/generate_schedule")
def generate_schedule(db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    generate_random_schedule(db)
    return RedirectResponse(url="/", status_code=303)


@app.get("/add_lesson", response_class=HTMLResponse)
def form_add_lesson(request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    return templates.TemplateResponse("add_lesson.html", {
        "request": request, "classes": db.query(SchoolClass).all(),
        "subjects": db.query(Subject).all(), "rooms": db.query(Room).all(),
        "teachers": db.query(Teacher).all(), "user": admin
    })


@app.post("/add_lesson")
def add_lesson(
        class_id: int = Form(...), subject_id: int = Form(...), teacher_id: int = Form(...),
        room_id: int = Form(...), day: int = Form(...), lesson_number: int = Form(...),
        db: Session = Depends(get_db), admin: User = Depends(require_admin)
):
    lesson = Lesson(class_id=class_id, subject_id=subject_id, teacher_id=teacher_id,
                    room_id=room_id, day=day, lesson_number=lesson_number)
    db.add(lesson)
    db.commit()
    return RedirectResponse(url="/", status_code=303)


@app.get("/delete_lesson", response_class=HTMLResponse)
def delete_lesson_form(request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    lessons = db.query(Lesson).options(joinedload(Lesson.school_class), joinedload(Lesson.subject)).all()
    return templates.TemplateResponse("delete_lesson.html", {"request": request, "lessons": lessons, "user": admin})


@app.post("/delete_lesson")
def delete_lesson(lesson_id: int = Form(...), db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    lesson = db.query(Lesson).filter_by(id=lesson_id).first()
    if lesson:
        db.delete(lesson)
        db.commit()
    return RedirectResponse(url="/", status_code=303)