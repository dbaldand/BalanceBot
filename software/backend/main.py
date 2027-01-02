from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

from auth import (
    ADMINISTRATOR,
    DELIVERY,
    FORBIDDEN,
    SESSION_COOKIE,
    SIGN_IN_REQUIRED,
    UNKNOWN_CREDENTIALS,
    authenticate,
    end_session,
    start_session,
    user_for_token,
)
from mission import QUEUED, TERMINAL_STATES
from proposal import propose_schedule
from robot_status import read_robot_status
from station_edits import (
    deletion_block,
    effective_stations,
    read_station_edits,
    validate_station_edits,
    write_station_edits,
)
from stations import load_stations
from travel import record_measurement, travel_matrix
from store import (
    ALREADY_DISPATCHED,
    DEFAULT_DATABASE,
    DELIVERY_ALREADY_CONFIRMED,
    ILLEGAL_TRANSITION,
    MISSION_ALREADY_ACTIVE,
    PICKUP_ALREADY_CONFIRMED,
    QUEUED_CANCEL_ONLY,
    connect,
    cancel_delivery,
    confirm_delivery,
    confirm_pickup,
    dispatch_delivery,
    fail_delivery,
    insert_delivery,
    list_deliveries,
    pause_delivery,
    recover_interrupted_missions,
    resume_delivery,
)

_CONFLICTS = {
    ILLEGAL_TRANSITION,
    MISSION_ALREADY_ACTIVE,
    ALREADY_DISPATCHED,
    PICKUP_ALREADY_CONFIRMED,
    DELIVERY_ALREADY_CONFIRMED,
    QUEUED_CANCEL_ONLY,
}
from updates import current_version, publish, wait_for_change
from validation import validate_delivery


def create_app(
    database: Path | None = None,
    stations_path: Path | None = None,
    travel_times=None,
    robot_location=None,
    now: datetime | None = None,
) -> FastAPI:
    database_path = database if database is not None else DEFAULT_DATABASE

    def clock() -> datetime:
        return now if now is not None else datetime.now().astimezone()

    def catalog(connection):
        return effective_stations(connection, load_stations(stations_path))

    def reschedule(connection):
        return propose_schedule(
            connection,
            catalog(connection),
            travel_times=travel_times,
            robot_location=robot_location,
            now=clock(),
        )
    startup = connect(database_path)
    try:
        recovered = recover_interrupted_missions(startup, clock())
    finally:
        startup.close()
    if recovered:
        publish()

    app = FastAPI(title="Balance Bot")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:5173"],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Content-Type"],
    )

    def signed_in(request: Request, *roles: str):
        connection = connect(database_path)
        try:
            user = user_for_token(connection, request.cookies.get(SESSION_COOKIE))
        finally:
            connection.close()
        if user is None:
            return None, JSONResponse(status_code=401, content={"message": SIGN_IN_REQUIRED})
        if roles and user["role"] not in roles:
            return None, JSONResponse(status_code=403, content={"message": FORBIDDEN})
        return user, None

    @app.post("/api/login")
    def post_login(body: dict):
        username = body.get("username") if isinstance(body, dict) else None
        password = body.get("password") if isinstance(body, dict) else None
        connection = connect(database_path)
        try:
            user = authenticate(connection, username, password)
            if user is None:
                return JSONResponse(status_code=401, content={"message": UNKNOWN_CREDENTIALS})
            token = start_session(connection, user["id"], clock())
        finally:
            connection.close()
        response = JSONResponse(content={"user": user})
        response.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="lax", path="/")
        return response

    @app.post("/api/logout")
    def post_logout(request: Request):
        connection = connect(database_path)
        try:
            end_session(connection, request.cookies.get(SESSION_COOKIE))
        finally:
            connection.close()
        response = JSONResponse(content={"ok": True})
        response.delete_cookie(SESSION_COOKIE, path="/")
        return response

    @app.get("/api/me")
    def get_me(request: Request):
        user, error = signed_in(request)
        if error is not None:
            return error
        return user

    @app.get("/api/robot")
    def get_robot(request: Request):
        _user, error = signed_in(request, DELIVERY, ADMINISTRATOR)
        if error is not None:
            return error
        connection = connect(database_path)
        try:
            return read_robot_status(connection)
        finally:
            connection.close()

    @app.get("/api/stations")
    def get_stations(request: Request):
        _user, error = signed_in(request, DELIVERY, ADMINISTRATOR)
        if error is not None:
            return error
        connection = connect(database_path)
        try:
            return catalog(connection)
        finally:
            connection.close()

    @app.get("/api/station-edits")
    def get_station_edits(request: Request):
        _user, error = signed_in(request, DELIVERY, ADMINISTRATOR)
        if error is not None:
            return error
        connection = connect(database_path)
        try:
            return {"edits": read_station_edits(connection)}
        finally:
            connection.close()

    @app.put("/api/station-edits")
    def put_station_edits(request: Request, body: dict):
        _user, error = signed_in(request, ADMINISTRATOR)
        if error is not None:
            return error
        document, message = validate_station_edits(body)
        if document is None:
            return JSONResponse(status_code=422, content={"message": message})
        connection = connect(database_path)
        try:
            blocked = deletion_block(connection, load_stations(stations_path), {station["id"] for station in document["stations"]})
            if blocked is not None:
                return JSONResponse(status_code=409, content={"message": blocked})
            saved = write_station_edits(connection, document)
        finally:
            connection.close()
        publish()
        return saved

    @app.get("/api/travel-times")
    def get_travel_times(request: Request):
        _user, error = signed_in(request, ADMINISTRATOR)
        if error is not None:
            return error
        connection = connect(database_path)
        try:
            return travel_matrix(connection, load_stations(stations_path))
        finally:
            connection.close()

    @app.post("/api/travel-measurements")
    def post_travel_measurement(request: Request, body: dict):
        _user, error = signed_in(request, ADMINISTRATOR)
        if error is not None:
            return error
        connection = connect(database_path)
        try:
            measurement, message = record_measurement(connection, body, catalog(connection)["stations"])
            if measurement is None:
                return JSONResponse(status_code=422, content={"message": message})
        finally:
            connection.close()
        publish()
        return JSONResponse(status_code=201, content=measurement)

    @app.get("/api/deliveries")
    def get_deliveries(request: Request):
        user, error = signed_in(request, DELIVERY, ADMINISTRATOR)
        if error is not None:
            return error
        connection = connect(database_path)
        try:
            return {
                "requests": list_deliveries(connection, user["id"]),
                "schedule": reschedule(connection),
            }
        finally:
            connection.close()

    @app.get("/api/deliveries/events")
    def delivery_events(request: Request):
        _user, error = signed_in(request, DELIVERY, ADMINISTRATOR)
        if error is not None:
            return error
        def stream():
            version = current_version()
            yield "retry: 2000\n\n"
            while True:
                version = wait_for_change(version)
                yield "data: refresh\n\n"

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post("/api/deliveries")
    def post_delivery(request: Request, body: dict):
        user, error = signed_in(request, DELIVERY, ADMINISTRATOR)
        if error is not None:
            return error
        current = clock()
        connection = connect(database_path)
        try:
            delivery, errors = validate_delivery(body, catalog(connection)["stations"], current)
            if delivery is None:
                return JSONResponse(status_code=422, content={"errors": errors})
            delivery["requesterId"] = user["id"]
            delivery["requesterName"] = user["name"]
            record = insert_delivery(connection, delivery, current)
            record["schedule"] = reschedule(connection)
        finally:
            connection.close()
        publish()
        return JSONResponse(status_code=201, content=record)

    @app.delete("/api/deliveries/{delivery_id}")
    def delete_delivery(delivery_id: str, request: Request):
        _user, error = signed_in(request, ADMINISTRATOR)
        if error:
            return error
        connection = connect(database_path)
        try:
            # Serialize with dispatch so a stale confirmation cannot remove a live mission.
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT status FROM deliveries WHERE id = ?", (delivery_id,)).fetchone()
            if row is None:
                return JSONResponse(status_code=404, content={"message": "Order no longer exists."})
            if row["status"] != QUEUED and row["status"] not in TERMINAL_STATES:
                return JSONResponse(status_code=409, content={"message": "Active and paused orders cannot be deleted."})
            connection.execute("DELETE FROM delivery_transitions WHERE delivery_id = ?", (delivery_id,))
            connection.execute("DELETE FROM deliveries WHERE id = ?", (delivery_id,))
            schedule = reschedule(connection)
            connection.commit()
        finally:
            connection.close()
        publish()
        return {"id": delivery_id, "schedule": schedule}

    @app.post("/api/deliveries/{delivery_id}/cancel")
    def post_cancel(delivery_id: str, request: Request):
        user, error = signed_in(request, DELIVERY, ADMINISTRATOR)
        if error is not None:
            return error
        return _mutation(
            database_path,
            delivery_id,
            user["id"],
            cancel_delivery,
            "You can only cancel your own requests.",
            owner=True,
        )

    @app.post("/api/deliveries/{delivery_id}/dispatch")
    def post_dispatch(delivery_id: str, request: Request):
        user, error = signed_in(request, ADMINISTRATOR)
        if error is not None:
            return error
        return _mutation(database_path, delivery_id, user["id"], dispatch_delivery, "", owner=False)

    @app.post("/api/deliveries/{delivery_id}/pause")
    def post_pause(delivery_id: str, request: Request, body: dict | None = None):
        user, error = signed_in(request, ADMINISTRATOR)
        if error is not None:
            return error
        reason = body.get("reason") if isinstance(body, dict) else None
        return _mutation(
            database_path,
            delivery_id,
            user["id"],
            lambda connection, delivery_id, requester_id, at: pause_delivery(
                connection, delivery_id, requester_id, at, reason
            ),
            "",
            owner=False,
        )

    @app.post("/api/deliveries/{delivery_id}/resume")
    def post_resume(delivery_id: str, request: Request):
        user, error = signed_in(request, ADMINISTRATOR)
        if error is not None:
            return error
        return _mutation(database_path, delivery_id, user["id"], resume_delivery, "", owner=False)

    @app.post("/api/deliveries/{delivery_id}/fail")
    def post_fail(delivery_id: str, request: Request, body: dict | None = None):
        user, error = signed_in(request, ADMINISTRATOR)
        if error is not None:
            return error
        reason = body.get("reason") if isinstance(body, dict) else None
        return _mutation(
            database_path,
            delivery_id,
            user["id"],
            lambda connection, delivery_id, requester_id, at: fail_delivery(
                connection, delivery_id, requester_id, at, reason
            ),
            "",
            owner=False,
        )

    @app.post("/api/deliveries/{delivery_id}/confirm-pickup")
    def post_confirm_pickup(delivery_id: str, request: Request):
        user, error = signed_in(request, DELIVERY, ADMINISTRATOR)
        if error is not None:
            return error
        return _mutation(
            database_path,
            delivery_id,
            user["id"],
            confirm_pickup,
            "You can only confirm pickup for your own requests.",
            owner=True,
        )

    @app.post("/api/deliveries/{delivery_id}/confirm-delivery")
    def post_confirm_delivery(delivery_id: str, request: Request):
        user, error = signed_in(request, DELIVERY, ADMINISTRATOR)
        if error is not None:
            return error
        return _mutation(
            database_path,
            delivery_id,
            user["id"],
            confirm_delivery,
            "You can only confirm delivery for your own requests.",
            owner=True,
        )

    def _mutation(database_path, delivery_id, requester_id, change, forbidden, owner: bool):
        if owner and requester_id is None:
            return JSONResponse(status_code=403, content={"message": forbidden})
        connection = connect(database_path)
        try:
            record, status, message = change(connection, delivery_id, requester_id or "", clock())
            if record is not None:
                record["schedule"] = reschedule(connection)
        finally:
            connection.close()
        if record is None:
            if status == 422:
                return JSONResponse(status_code=422, content={"errors": {"reason": message}})
            if status == 403:
                message = forbidden
            elif status == 404:
                message = "That request was not found."
            elif message not in _CONFLICTS:
                message = ILLEGAL_TRANSITION
            return JSONResponse(status_code=status, content={"message": message})
        publish()
        return record

    return app


app = create_app()
