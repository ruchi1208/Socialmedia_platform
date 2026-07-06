from fastapi import APIRouter, Depends, HTTPException, Request, Query
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from sqlalchemy import text, func, desc, and_, or_
from datetime import datetime, timedelta, date
from typing import Optional
import math

from backend.fastapi_app.core.database import get_db
from backend.fastapi_app.models.user import User
from backend.fastapi_app.models.posts import Post
from backend.fastapi_app.models.stories import Story
from backend.fastapi_app.models.core import Reel
from backend.fastapi_app.models.notification import Notification
from backend.fastapi_app.models.comments import Comment
from backend.fastapi_app.models.messages import Message
from backend.fastapi_app.models.conversations import Conversation
from backend.fastapi_app.models.profile import Profile

router = APIRouter(prefix="/admin", tags=["admin"])
templates = Jinja2Templates(directory="frontend/templates")

# ─── Admin Auth Guard ──────────────────────────────────────────────────────

ADMIN_EMAILS = {"socialbuddyup@gmail.com"}


def require_admin(request: Request, db: Session = Depends(get_db)):
    admin_id = request.session.get("admin_id")
    if not admin_id:
        raise HTTPException(status_code=303, headers={"Location": "/admin/login"})
    user = db.query(User).filter(User.id == admin_id).first()
    if not user or user.email not in ADMIN_EMAILS:
        raise HTTPException(status_code=403, detail="Access denied")
    return user


# ─── Login ────────────────────────────────────────────────────────────────



@router.get("/login", response_class=HTMLResponse)
async def admin_login_page(request: Request):
    if request.session.get("admin_id"):
        return RedirectResponse("/admin/dashboard")
    return templates.TemplateResponse("admin/login.html", {"request": request, "error": None})


@router.post("/login")
async def admin_login(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    email = form.get("email", "").strip().lower()
    password = form.get("password", "")

    if email not in ADMIN_EMAILS:
        return templates.TemplateResponse("admin/login.html", {
            "request": request, "error": "Access denied."
        })

    user = db.query(User).filter(User.email == email).first()
    if not user:
        return templates.TemplateResponse("admin/login.html", {
            "request": request, "error": "Invalid credentials."
        })

    from passlib.context import CryptContext
    pwd = CryptContext(schemes=["bcrypt"])
    if not pwd.verify(password, user.password):
        return templates.TemplateResponse("admin/login.html", {
            "request": request, "error": "Invalid credentials."
        })

    request.session["admin_id"] = str(user.id)
    return RedirectResponse("/admin/dashboard", status_code=303)

@router.get("/logout")
async def admin_logout(request: Request):
    request.session.clear()
    return RedirectResponse("/admin/login", status_code=302)


# ─── Dashboard ────────────────────────────────────────────────────────────

@router.get("/dashboard", response_class=HTMLResponse)
async def dashboard(
    request: Request,
    db: Session = Depends(get_db),
    admin=Depends(require_admin)
):
    today = date.today()

    total_users   = db.query(func.count(User.id)).scalar() or 0
    total_posts   = db.query(func.count(Post.id)).scalar() or 0
    total_reels   = db.query(func.count(Reel.id)).scalar() or 0
    total_stories = db.query(func.count(Story.id)).scalar() or 0

    try:
        pending_reports = db.execute(
            text("SELECT COUNT(*) FROM reports WHERE status = 'pending'")
        ).scalar() or 0
    except Exception:
        pending_reports = 0

    try:
        posts_today = db.execute(
            text("SELECT COUNT(*) FROM posts WHERE DATE(created_at) = :d"), {"d": today}
        ).scalar() or 0
    except Exception:
        posts_today = 0

    try:
        msgs_today = db.execute(
            text("SELECT COUNT(*) FROM messages WHERE DATE(created_at) = :d"), {"d": today}
        ).scalar() or 0
    except Exception:
        msgs_today = 0

    # ✅ FIX: Actual signup trend query (was always 0 before)
    signups_by_day = []
    for i in range(6, -1, -1):
        d = today - timedelta(days=i)
        try:
            count = db.execute(
                text("""
                    SELECT COUNT(*) FROM users u
                    JOIN profiles p ON p.user_id = u.id
                    WHERE DATE(p.created_at) = :d
                """),
                {"d": d}
            ).scalar() or 0
        except Exception:
            # profiles ma created_at nathi to users table try karo
            try:
                count = db.execute(
                    text("SELECT COUNT(*) FROM users WHERE DATE(created_at) = :d"),
                    {"d": d}
                ).scalar() or 0
            except Exception:
                count = 0
        signups_by_day.append({"day": d.strftime("%a"), "date": str(d), "count": count})

    try:
        recent_users = db.execute(text("""
            SELECT u.id, p.username, p.full_name, p.avatar, p.email, p.is_private
            FROM users u
            JOIN profiles p ON p.user_id = u.id
            ORDER BY p.id DESC
            LIMIT 5
        """)).fetchall()
    except Exception:
        recent_users = []

    try:
        recent_activity = db.execute(text("""
            SELECT n.type, n.created_at,
                   sp.username as sender_username,
                   rp.username as receiver_username,
                   n.post_id, n.story_id
            FROM notifications n
            LEFT JOIN profiles sp ON sp.user_id = n.sender_id
            LEFT JOIN profiles rp ON rp.user_id = n.receiver_id
            ORDER BY n.created_at DESC
            LIMIT 8
        """)).fetchall()
    except Exception:
        recent_activity = []

    return templates.TemplateResponse("admin/dashboard.html", {
        "request": request,
        "admin": admin,
        "stats": {
            "total_users":     total_users,
            "total_posts":     total_posts,
            "total_reels":     total_reels,
            "total_stories":   total_stories,
            "pending_reports": pending_reports,
            "posts_today":     posts_today,
            "msgs_today":      msgs_today,
        },
        "signups_by_day":  signups_by_day,
        "recent_users":    recent_users,
        "recent_activity": recent_activity,
    })


# ─── Users ────────────────────────────────────────────────────────────────

@router.get("/users", response_class=HTMLResponse)
async def users_list(
    request: Request,
    db: Session = Depends(get_db),
    admin=Depends(require_admin),
    page: int = Query(1, ge=1),
    search: str = Query(""),
    status: str = Query("all"),
    sort: str = Query("newest"),
):
    PER_PAGE = 20
    offset = (page - 1) * PER_PAGE

    base_query = """
        SELECT
            u.id, p.username, p.full_name, p.email, p.avatar,
            p.is_private,
            COALESCE(u.is_banned, false) AS is_banned,
            COALESCE(u.is_deactivated, false) AS is_deactivated,
            (SELECT COUNT(*) FROM posts WHERE author_id = u.id) AS post_count,
            (SELECT COUNT(*) FROM follows WHERE following_id = u.id) AS follower_count,
            (SELECT COUNT(*) FROM follows WHERE follower_id = u.id) AS following_count,
            (SELECT COUNT(*) FROM stories WHERE author_id = u.id AND expires_at > NOW()) AS active_stories
        FROM users u
        JOIN profiles p ON p.user_id = u.id
        WHERE 1=1
    """
    params = {}

    if search:
        base_query += " AND (p.username ILIKE :search OR p.email ILIKE :search OR p.full_name ILIKE :search)"
        params["search"] = f"%{search}%"

    if status == "private":
        base_query += " AND p.is_private = true"
    elif status == "public":
        base_query += " AND (p.is_private = false OR p.is_private IS NULL)"
    elif status == "banned":
        base_query += " AND u.is_banned = true"
    elif status == "deactivated":
        base_query += " AND u.is_deactivated = true"

    count_query = f"SELECT COUNT(*) FROM ({base_query}) sub"
    total = db.execute(text(count_query), params).scalar() or 0

    order_map = {
        "newest":    "p.id DESC",
        "posts":     "post_count DESC",
        "followers": "follower_count DESC",
    }
    base_query += f" ORDER BY {order_map.get(sort, 'p.id DESC')} LIMIT :limit OFFSET :offset"
    params["limit"] = PER_PAGE
    params["offset"] = offset

    users = db.execute(text(base_query), params).fetchall()
    total_pages = max(1, math.ceil(total / PER_PAGE))

    return templates.TemplateResponse("admin/users.html", {
        "request":     request,
        "admin":       admin,
        "users":       users,
        "total":       total,
        "page":        page,
        "total_pages": total_pages,
        "search":      search,
        "status":      status,
        "sort":        sort,
    })


@router.get("/users/export")
async def export_users(
    db: Session = Depends(get_db),
    admin=Depends(require_admin)
):
    # ✅ FIX: Actual CSV export
    import csv
    import io
    from fastapi.responses import StreamingResponse

    try:
        rows = db.execute(text("""
            SELECT p.username, p.full_name, p.email, p.is_private,
                   COALESCE(u.is_banned, false) AS is_banned,
                   (SELECT COUNT(*) FROM posts WHERE author_id = u.id) AS posts,
                   (SELECT COUNT(*) FROM follows WHERE following_id = u.id) AS followers
            FROM users u
            JOIN profiles p ON p.user_id = u.id
            ORDER BY p.id DESC
        """)).fetchall()
    except Exception:
        rows = []

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Username", "Full Name", "Email", "Private", "Banned", "Posts", "Followers"])
    for row in rows:
        writer.writerow(list(row))

    output.seek(0)
    filename = f"users_export_{date.today()}.csv"
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


@router.get("/users/{user_id}", response_class=HTMLResponse)
async def user_detail(
    user_id: str,
    request: Request,
    db: Session = Depends(get_db),
    admin=Depends(require_admin),
):
    user = db.execute(text("""
        SELECT u.id, p.username, p.full_name, p.email, p.avatar,
               p.bio, p.website, p.is_private, p.gender, p.phone,
               COALESCE(u.is_banned, false) AS is_banned,
               COALESCE(u.is_deactivated, false) AS is_deactivated,
               (SELECT COUNT(*) FROM posts WHERE author_id = u.id) AS post_count,
               (SELECT COUNT(*) FROM follows WHERE following_id = u.id) AS followers,
               (SELECT COUNT(*) FROM follows WHERE follower_id = u.id) AS following,
               (SELECT COUNT(*) FROM stories WHERE author_id = u.id) AS story_count,
               (SELECT COUNT(*) FROM reels WHERE user_id = u.id) AS reel_count
        FROM users u JOIN profiles p ON p.user_id = u.id
        WHERE u.id = :uid
    """), {"uid": user_id}).fetchone()

    if not user:
        raise HTTPException(404, "User not found")

    try:
        recent_posts = db.execute(text("""
            SELECT id, content, image, created_at,
                   (SELECT COUNT(*) FROM post_likes WHERE post_id = posts.id) AS likes,
                   (SELECT COUNT(*) FROM comments WHERE post_id = posts.id) AS comments
            FROM posts WHERE author_id = :uid ORDER BY created_at DESC LIMIT 6
        """), {"uid": user_id}).fetchall()
    except Exception:
        recent_posts = []

    try:
        reports_against = db.execute(text("""
            SELECT rr.reason, rr.status, rr.created_at,
                   p.username AS reporter_username
            FROM reports rr
            JOIN profiles p ON p.user_id = rr.reporter_id
            WHERE rr.reported_user_id = :uid
            ORDER BY rr.created_at DESC LIMIT 5
        """), {"uid": user_id}).fetchall()
    except Exception:
        reports_against = []

    return templates.TemplateResponse("admin/user_detail.html", {
        "request":         request,
        "admin":           admin,
        "user":            user,
        "recent_posts":    recent_posts,
        "reports_against": reports_against,
    })


# ✅ FIX: Proper ban system — is_banned column use karo, users table update karo
@router.post("/users/{user_id}/ban")
async def ban_user(
    user_id: str,
    request: Request,
    db: Session = Depends(get_db),
    admin=Depends(require_admin)
):
    form = await request.form()
    reason = form.get("reason", "Terms of service violation")

    try:
        # is_banned flag set karo directly User table ma
        result = db.execute(
            text("UPDATE users SET is_banned = true, ban_reason = :reason, banned_at = NOW() WHERE id = :uid"),
            {"uid": user_id, "reason": reason}
        )
        # Active sessions invalidate karo
        db.execute(
            text("UPDATE login_sessions SET is_active = false WHERE user_id = :uid"),
            {"uid": user_id}
        )
        db.commit()

        if result.rowcount == 0:
            return JSONResponse({"success": False, "message": "User maḷyo nathi"}, status_code=404)

        return JSONResponse({"success": True, "message": "User ban thayo ane sessions terminate thaya"})
    except Exception as e:
        db.rollback()
        # Fallback — is_banned column na hoy to
        return JSONResponse(
            {"success": False, "message": f"Error: {str(e)}. User model ma is_banned column umeravo."},
            status_code=500
        )


@router.post("/users/{user_id}/unban")
async def unban_user(
    user_id: str,
    request: Request,
    db: Session = Depends(get_db),
    admin=Depends(require_admin)
):
    try:
        result = db.execute(
            text("UPDATE users SET is_banned = false, ban_reason = NULL, banned_at = NULL WHERE id = :uid"),
            {"uid": user_id}
        )
        db.commit()

        if result.rowcount == 0:
            return JSONResponse({"success": False, "message": "User maḷyo nathi"}, status_code=404)

        return JSONResponse({"success": True, "message": "User unban thayo"})
    except Exception as e:
        db.rollback()
        return JSONResponse({"success": False, "message": str(e)}, status_code=500)


@router.delete("/users/{user_id}")
async def delete_user(
    user_id: str,
    request: Request,
    db: Session = Depends(get_db),
    admin=Depends(require_admin)
):
    try:
        db.execute(text("""
            UPDATE profiles SET
                username = 'deleted_' || LEFT(:uid::text, 8),
                email = 'deleted_' || LEFT(:uid::text, 8) || '@deleted.com',
                bio = NULL, avatar = NULL, full_name = 'Deleted User'
            WHERE user_id = :uid
        """), {"uid": user_id})
        db.commit()
    except Exception:
        db.rollback()
        return JSONResponse({"success": False})
    return JSONResponse({"success": True, "message": "User deleted"})


# ─── Content ──────────────────────────────────────────────────────────────

@router.get("/content", response_class=HTMLResponse)
async def content_list(
    request: Request,
    db: Session = Depends(get_db),
    admin=Depends(require_admin),
    tab: str = Query("posts"),
    page: int = Query(1, ge=1),
    search: str = Query(""),
):
    PER_PAGE = 20
    offset = (page - 1) * PER_PAGE
    items = []
    total = 0

    try:
        if tab == "posts":
            base = """
                SELECT po.id, po.content, po.image, po.created_at, po.location,
                       p.username, p.avatar,
                       (SELECT COUNT(*) FROM post_likes WHERE post_id = po.id) AS likes,
                       (SELECT COUNT(*) FROM comments WHERE post_id = po.id) AS comment_count
                FROM posts po JOIN profiles p ON p.user_id = po.author_id
            """
            where = "WHERE 1=1"
            params = {}
            if search:
                where += " AND (po.content ILIKE :s OR p.username ILIKE :s)"
                params["s"] = f"%{search}%"
            total = db.execute(text(f"SELECT COUNT(*) FROM ({base} {where}) sub"), params).scalar() or 0
            items = db.execute(text(f"{base} {where} ORDER BY po.created_at DESC LIMIT :l OFFSET :o"),
                               {**params, "l": PER_PAGE, "o": offset}).fetchall()

        elif tab == "reels":
            base = """
                SELECT r.id, r.caption, r.video_url, r.thumbnail_url, r.created_at,
                       r.views_count, r.likes_count, r.comments_count, r.status,
                       p.username, p.avatar
                FROM reels r JOIN profiles p ON p.user_id = r.user_id
            """
            where = "WHERE 1=1"
            params = {}
            if search:
                where += " AND (r.caption ILIKE :s OR p.username ILIKE :s)"
                params["s"] = f"%{search}%"
            total = db.execute(text(f"SELECT COUNT(*) FROM ({base} {where}) sub"), params).scalar() or 0
            items = db.execute(text(f"{base} {where} ORDER BY r.created_at DESC LIMIT :l OFFSET :o"),
                               {**params, "l": PER_PAGE, "o": offset}).fetchall()

        elif tab == "stories":
            base = """
                SELECT s.id, s.media_url, s.media_type, s.caption, s.created_at, s.expires_at, s.privacy,
                       p.username, p.avatar,
                       (SELECT COUNT(*) FROM story_views WHERE story_id = s.id) AS view_count
                FROM stories s JOIN profiles p ON p.user_id = s.author_id
            """
            where = "WHERE s.expires_at > NOW()"
            params = {}
            if search:
                where += " AND p.username ILIKE :s"
                params["s"] = f"%{search}%"
            total = db.execute(text(f"SELECT COUNT(*) FROM ({base} {where}) sub"), params).scalar() or 0
            items = db.execute(text(f"{base} {where} ORDER BY s.created_at DESC LIMIT :l OFFSET :o"),
                               {**params, "l": PER_PAGE, "o": offset}).fetchall()

        elif tab == "comments":
            base = """
                SELECT c.id, c.content, c.created_at, c.post_id,
                       p.username, p.avatar,
                       (SELECT COUNT(*) FROM comment_likes WHERE comment_id = c.id) AS likes
                FROM comments c JOIN profiles p ON p.user_id = c.user_id
            """
            where = "WHERE 1=1"
            params = {}
            if search:
                where += " AND (c.content ILIKE :s OR p.username ILIKE :s)"
                params["s"] = f"%{search}%"
            total = db.execute(text(f"SELECT COUNT(*) FROM ({base} {where}) sub"), params).scalar() or 0
            items = db.execute(text(f"{base} {where} ORDER BY c.created_at DESC LIMIT :l OFFSET :o"),
                               {**params, "l": PER_PAGE, "o": offset}).fetchall()
    except Exception as e:
        print(f"Content error: {e}")

    total_pages = max(1, math.ceil(total / PER_PAGE))
    return templates.TemplateResponse("admin/content.html", {
        "request":     request,
        "admin":       admin,
        "tab":         tab,
        "items":       items,
        "total":       total,
        "page":        page,
        "total_pages": total_pages,
        "search":      search,
    })


@router.delete("/content/post/{post_id}")
async def delete_post(post_id: int, db: Session = Depends(get_db), admin=Depends(require_admin)):
    try:
        db.execute(text("DELETE FROM post_likes WHERE post_id = :id"), {"id": post_id})
        db.execute(text("DELETE FROM comments WHERE post_id = :id"), {"id": post_id})
        db.execute(text("DELETE FROM posts WHERE id = :id"), {"id": post_id})
        db.commit()
    except Exception:
        db.rollback()
        return JSONResponse({"success": False})
    return JSONResponse({"success": True})


@router.delete("/content/reel/{reel_id}")
async def delete_reel(reel_id: str, db: Session = Depends(get_db), admin=Depends(require_admin)):
    try:
        db.execute(text("UPDATE reels SET status = 'deleted' WHERE id = :id"), {"id": reel_id})
        db.commit()
    except Exception:
        db.rollback()
    return JSONResponse({"success": True})


@router.delete("/content/story/{story_id}")
async def delete_story(story_id: int, db: Session = Depends(get_db), admin=Depends(require_admin)):
    try:
        db.execute(text("DELETE FROM stories WHERE id = :id"), {"id": story_id})
        db.commit()
    except Exception:
        db.rollback()
    return JSONResponse({"success": True})


@router.delete("/content/comment/{comment_id}")
async def delete_comment(comment_id: int, db: Session = Depends(get_db), admin=Depends(require_admin)):
    try:
        db.execute(text("DELETE FROM comment_likes WHERE comment_id = :id"), {"id": comment_id})
        db.execute(text("DELETE FROM comments WHERE id = :id OR parent_id = :id"), {"id": comment_id})
        db.commit()
    except Exception:
        db.rollback()
    return JSONResponse({"success": True})


# ─── Moderation ────────────────────────────────────────────────────────────

@router.get("/moderation", response_class=HTMLResponse)
async def moderation(
    request: Request,
    db: Session = Depends(get_db),
    admin=Depends(require_admin),
    status: str = Query("pending"),
):
    try:
        reports = db.execute(text("""
            SELECT rr.id, rr.reason, rr.description, rr.status, rr.created_at, rr.reviewed_at,
                   rp.username AS reporter_username, rp.avatar AS reporter_avatar,
                   ru.username AS reported_username, ru.avatar AS reported_avatar,
                   rr.reel_id, rr.reported_user_id,
                   r.thumbnail_url AS reel_thumb, r.caption AS reel_caption
            FROM reports rr
            LEFT JOIN profiles rp ON rp.user_id = rr.reporter_id
            LEFT JOIN profiles ru ON ru.user_id = rr.reported_user_id
            LEFT JOIN reels r ON r.id = rr.reel_id
            WHERE rr.status = :status
            ORDER BY rr.created_at DESC
            LIMIT 50
        """), {"status": status}).fetchall()

        counts = db.execute(text("""
            SELECT status, COUNT(*) FROM reports GROUP BY status
        """)).fetchall()
        count_map = {row[0]: row[1] for row in counts}
    except Exception:
        reports = []
        count_map = {}

    return templates.TemplateResponse("admin/moderation.html", {
        "request":   request,
        "admin":     admin,
        "reports":   reports,
        "status":    status,
        "count_map": count_map,
    })


@router.post("/moderation/{report_id}/resolve")
async def resolve_report(
    report_id: str,
    request: Request,
    db: Session = Depends(get_db),
    admin=Depends(require_admin)
):
    form = await request.form()
    action = form.get("action", "dismissed")
    try:
        db.execute(text("""
            UPDATE reports SET status = :action, reviewed_at = NOW() WHERE id = :id
        """), {"action": action, "id": report_id})
        db.commit()
    except Exception:
        db.rollback()
    return JSONResponse({"success": True})


# ─── Analytics ────────────────────────────────────────────────────────────

@router.get("/analytics", response_class=HTMLResponse)
async def analytics(
    request: Request,
    db: Session = Depends(get_db),
    admin=Depends(require_admin),
):
    try:
        posts_trend = db.execute(text("""
            SELECT DATE(created_at) AS d, COUNT(*) AS cnt
            FROM posts
            WHERE created_at >= NOW() - INTERVAL '30 days'
            GROUP BY d ORDER BY d
        """)).fetchall()
    except Exception:
        posts_trend = []

    try:
        top_users = db.execute(text("""
            SELECT p.username, p.avatar,
                   COUNT(f.id) AS followers,
                   (SELECT COUNT(*) FROM posts WHERE author_id = u.id) AS posts
            FROM users u
            JOIN profiles p ON p.user_id = u.id
            LEFT JOIN follows f ON f.following_id = u.id
            GROUP BY u.id, p.username, p.avatar
            ORDER BY followers DESC LIMIT 10
        """)).fetchall()
    except Exception:
        top_users = []

    try:
        top_posts = db.execute(text("""
            SELECT po.id, po.content, po.image,
                   p.username,
                   COUNT(pl.post_id) AS likes,
                   (SELECT COUNT(*) FROM comments WHERE post_id = po.id) AS comments
            FROM posts po
            JOIN profiles p ON p.user_id = po.author_id
            LEFT JOIN post_likes pl ON pl.post_id = po.id
            GROUP BY po.id, po.content, po.image, p.username
            ORDER BY likes DESC LIMIT 8
        """)).fetchall()
    except Exception:
        top_posts = []

    try:
        story_views_week = db.execute(text("""
            SELECT DATE(viewed_at) AS d, COUNT(*) AS cnt
            FROM story_views
            WHERE viewed_at >= NOW() - INTERVAL '7 days'
            GROUP BY d ORDER BY d
        """)).fetchall()
    except Exception:
        story_views_week = []

    try:
        reel_stats = db.execute(text("""
            SELECT
                COUNT(*) AS total,
                SUM(views_count) AS total_views,
                SUM(likes_count) AS total_likes,
                AVG(views_count)::int AS avg_views
            FROM reels WHERE status = 'published'
        """)).fetchone()
    except Exception:
        reel_stats = None

    try:
        trending_tags = db.execute(text("""
            SELECT h.tag, h.use_count
            FROM hashtags h
            ORDER BY h.use_count DESC LIMIT 10
        """)).fetchall()
    except Exception:
        trending_tags = []

    try:
        msg_trend = db.execute(text("""
            SELECT DATE(created_at) AS d, COUNT(*) AS cnt
            FROM messages
            WHERE created_at >= NOW() - INTERVAL '7 days'
            GROUP BY d ORDER BY d
        """)).fetchall()
    except Exception:
        msg_trend = []

    return templates.TemplateResponse("admin/analytics.html", {
        "request":          request,
        "admin":            admin,
        "posts_trend":      posts_trend,
        "top_users":        top_users,
        "top_posts":        top_posts,
        "story_views_week": story_views_week,
        "reel_stats":       reel_stats,
        "trending_tags":    trending_tags,
        "msg_trend":        msg_trend,
    })


# ─── Live Stats API ────────────────────────────────────────────────────────

@router.get("/api/live-stats")
async def live_stats(db: Session = Depends(get_db), admin=Depends(require_admin)):
    today = date.today()

    try:
        posts_today = db.execute(
            text("SELECT COUNT(*) FROM posts WHERE DATE(created_at) = :d"), {"d": today}
        ).scalar() or 0
    except Exception:
        posts_today = 0

    try:
        messages_today = db.execute(
            text("SELECT COUNT(*) FROM messages WHERE DATE(created_at) = :d"), {"d": today}
        ).scalar() or 0
    except Exception:
        messages_today = 0

    try:
        pending_reports = db.execute(
            text("SELECT COUNT(*) FROM reports WHERE status = 'pending'")
        ).scalar() or 0
    except Exception:
        pending_reports = 0

    try:
        active_stories = db.execute(
            text("SELECT COUNT(*) FROM stories WHERE expires_at > NOW()")
        ).scalar() or 0
    except Exception:
        active_stories = 0

    
    try:
        new_users_today = db.execute(
            text("""
                SELECT COUNT(*) FROM users u
                JOIN profiles p ON p.user_id = u.id
                WHERE DATE(p.created_at) = :d
            """),
            {"d": today}
        ).scalar() or 0
    except Exception:
        try:
            new_users_today = db.execute(
                text("SELECT COUNT(*) FROM users WHERE DATE(created_at) = :d"),
                {"d": today}
            ).scalar() or 0
        except Exception:
            new_users_today = 0

    return JSONResponse({
        "posts_today":     posts_today,
        "messages_today":  messages_today,
        "new_users_today": new_users_today,
        "pending_reports": pending_reports,
        "active_stories":  active_stories,
    })


# ─── Settings ─────────────────────────────────────────────────────────────

@router.get("/settings", response_class=HTMLResponse)
async def settings_page(
    request: Request,
    db: Session = Depends(get_db),
    admin=Depends(require_admin)
):
    try:
        db_size = db.execute(text("SELECT pg_size_pretty(pg_database_size(current_database()))")).scalar()
    except Exception:
        db_size = "N/A"
    try:
        table_counts = db.execute(text("""
            SELECT relname, n_live_tup
            FROM pg_stat_user_tables
            ORDER BY n_live_tup DESC LIMIT 10
        """)).fetchall()
    except Exception:
        table_counts = []

    return templates.TemplateResponse("admin/settings.html", {
        "request":      request,
        "admin":        admin,
        "db_size":      db_size,
        "table_counts": table_counts,
    })