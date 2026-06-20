from datetime import datetime
from enum import Enum

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


app = FastAPI(title="Flight Booker API")
templates = Jinja2Templates(directory="templates")

DATABASE_URL = "sqlite+aiosqlite:///./flight_booker.db"

engine = create_async_engine(DATABASE_URL, echo=False)
AsyncSessionLocal = sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class RoleType(str, Enum):
    user = "user"
    admin = "admin"


class ClassType(str, Enum):
    economy = "economy"
    business = "business"


class UserDB(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    username: Mapped[str] = mapped_column(String, unique=True, index=True)
    password: Mapped[str] = mapped_column(String)
    full_name: Mapped[str] = mapped_column(String)
    role: Mapped[str] = mapped_column(String, default="user")


class FlightDB(Base):
    __tablename__ = "flights"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    flight_number: Mapped[str] = mapped_column(String, index=True)
    destination: Mapped[str] = mapped_column(String, index=True)
    departure_time: Mapped[datetime] = mapped_column(DateTime)
    base_price: Mapped[float] = mapped_column(Float)
    baggage_included: Mapped[bool] = mapped_column(Boolean)
    available_seats: Mapped[int] = mapped_column(Integer)


class BookingDB(Base):
    __tablename__ = "bookings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    flight_id: Mapped[int] = mapped_column(ForeignKey("flights.id"))
    class_type: Mapped[str] = mapped_column(String)
    extra_baggage: Mapped[bool] = mapped_column(Boolean)
    final_price: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class FlightCreate(BaseModel):
    flight_number: str
    destination: str
    departure_time: datetime
    base_price: float
    baggage_included: bool
    available_seats: int = Field(ge=0)


class FlightResponse(FlightCreate):
    id: int

    class Config:
        from_attributes = True


class UserResponse(BaseModel):
    id: int
    username: str
    full_name: str
    role: str

    class Config:
        from_attributes = True


class BookingCreate(BaseModel):
    user_id: int
    flight_id: int
    class_type: ClassType = ClassType.economy
    extra_baggage: bool = False


async def get_db():
    async with AsyncSessionLocal() as db:
        yield db


@app.on_event("startup")
async def on_startup():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


@app.get("/", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse(request=request, name="index.html", context={})


@app.get("/user", response_class=HTMLResponse)
async def user_page(request: Request):
    return templates.TemplateResponse(request=request, name="user.html", context={})


@app.get("/admin", response_class=HTMLResponse)
async def admin_page(request: Request):
    return templates.TemplateResponse(request=request, name="admin.html", context={})


@app.get("/admin/user", response_class=HTMLResponse)
async def admin_user_page(request: Request):
    return templates.TemplateResponse(request=request, name="admin_user.html", context={})


@app.post("/register")
async def register(
    username: str = Form(...),
    password: str = Form(...),
    full_name: str = Form(...),
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(select(UserDB).where(UserDB.username == username))
    user = result.scalar_one_or_none()

    if user:
        raise HTTPException(status_code=400, detail="User already exists")

    new_user = UserDB(
        username=username,
        password=password,
        full_name=full_name,
        role="user"
    )

    db.add(new_user)
    await db.commit()

    return {"message": "User registered successfully"}


@app.post("/login")
async def login(
    username: str = Form(...),
    password: str = Form(...),
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        select(UserDB).where(
            UserDB.username == username,
            UserDB.password == password
        )
    )
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=401, detail="Invalid login or password")

    return {
        "id": user.id,
        "username": user.username,
        "full_name": user.full_name,
        "role": user.role
    }


@app.get("/users", response_model=list[UserResponse])
async def get_users(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(UserDB))
    return result.scalars().all()


@app.put("/users/{user_id}", response_model=UserResponse)
async def update_user(
    user_id: int,
    username: str,
    full_name: str,
    password: str,
    role: RoleType,
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(select(UserDB).where(UserDB.id == user_id))
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    user.username = username
    user.full_name = full_name
    user.password = password
    user.role = role.value

    await db.commit()
    await db.refresh(user)

    return user


@app.delete("/users/{user_id}", status_code=204)
async def delete_user(user_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(UserDB).where(UserDB.id == user_id))
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    await db.delete(user)
    await db.commit()


@app.get("/flights", response_model=list[FlightResponse])
async def get_flights(
    destination: str | None = None,
    skip: int = 0,
    limit: int = 20,
    db: AsyncSession = Depends(get_db)
):
    query = select(FlightDB)

    if destination:
        query = query.where(FlightDB.destination == destination)

    query = query.offset(skip).limit(limit)

    result = await db.execute(query)
    return result.scalars().all()


@app.post("/flights", response_model=FlightResponse, status_code=201)
async def create_flight(flight: FlightCreate, db: AsyncSession = Depends(get_db)):
    new_flight = FlightDB(**flight.model_dump())

    db.add(new_flight)
    await db.commit()
    await db.refresh(new_flight)

    return new_flight


@app.put("/flights/{flight_id}", response_model=FlightResponse)
async def update_flight(
    flight_id: int,
    updated_flight: FlightCreate,
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(select(FlightDB).where(FlightDB.id == flight_id))
    flight = result.scalar_one_or_none()

    if not flight:
        raise HTTPException(status_code=404, detail="Flight not found")

    for key, value in updated_flight.model_dump().items():
        setattr(flight, key, value)

    await db.commit()
    await db.refresh(flight)

    return flight


@app.delete("/flights/{flight_id}", status_code=204)
async def delete_flight(flight_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(FlightDB).where(FlightDB.id == flight_id))
    flight = result.scalar_one_or_none()

    if not flight:
        raise HTTPException(status_code=404, detail="Flight not found")

    await db.delete(flight)
    await db.commit()


@app.post("/bookings")
async def create_booking(
    booking: BookingCreate,
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(select(FlightDB).where(FlightDB.id == booking.flight_id))
    flight = result.scalar_one_or_none()

    if not flight:
        raise HTTPException(status_code=404, detail="Flight not found")

    if flight.available_seats <= 0:
        raise HTTPException(status_code=400, detail="No available seats")

    final_price = flight.base_price

    if booking.class_type == ClassType.business:
        final_price *= 2

    if booking.extra_baggage and not flight.baggage_included:
        final_price += 15000

    new_booking = BookingDB(
        user_id=booking.user_id,
        flight_id=booking.flight_id,
        class_type=booking.class_type.value,
        extra_baggage=booking.extra_baggage,
        final_price=final_price
    )

    flight.available_seats -= 1

    db.add(new_booking)
    await db.commit()
    await db.refresh(new_booking)

    return {
        "message": "Ticket booked successfully",
        "booking_id": new_booking.id,
        "final_price": final_price
    }


@app.get("/bookings")
async def get_bookings(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(BookingDB, UserDB, FlightDB)
        .join(UserDB, BookingDB.user_id == UserDB.id)
        .join(FlightDB, BookingDB.flight_id == FlightDB.id)
    )

    bookings = []

    for booking, user, flight in result.all():
        bookings.append({
            "id": booking.id,
            "user_id": user.id,
            "username": user.username,
            "full_name": user.full_name,
            "flight_id": flight.id,
            "flight_number": flight.flight_number,
            "destination": flight.destination,
            "departure_time": flight.departure_time,
            "class_type": booking.class_type,
            "extra_baggage": booking.extra_baggage,
            "final_price": booking.final_price
        })

    return bookings


@app.get("/bookings/user/{user_id}")
async def get_user_bookings(user_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(BookingDB, FlightDB)
        .join(FlightDB, BookingDB.flight_id == FlightDB.id)
        .where(BookingDB.user_id == user_id)
    )

    bookings = []

    for booking, flight in result.all():
        bookings.append({
            "id": booking.id,
            "flight_number": flight.flight_number,
            "destination": flight.destination,
            "departure_time": flight.departure_time,
            "class_type": booking.class_type,
            "extra_baggage": booking.extra_baggage,
            "final_price": booking.final_price
        })

    return bookings


@app.delete("/bookings/{booking_id}", status_code=204)
async def delete_booking(booking_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(BookingDB).where(BookingDB.id == booking_id))
    booking = result.scalar_one_or_none()

    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")

    await db.delete(booking)
    await db.commit()