from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from backend.fastapi_app.core.database import get_db
from backend.fastapi_app.models.user import User
from backend.fastapi_app.models.posts import Post
from backend.fastapi_app.models.comments import Comment
from backend.fastapi_app.schemas.comment_schema import CommentCreate, CommentResponse
from datetime import datetime
from backend.fastapi_app.models.notification import Notification

# ✅ KEY FIX: No prefix here — prefix is set in main.py as "/api/comments"
router = APIRouter(tags=["comments"])


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    user_id = request.session.get("user_id")
    if not user_id:
        raise HTTPException(status_code=401, detail="Login required")
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user


# ── GET all comments for a post ──────────────────────────
# URL: GET /api/comments/post/{post_id}
@router.get("/post/{post_id}", response_model=list[CommentResponse])
def get_post_comments(
    post_id: int,
    request: Request,
    db: Session = Depends(get_db)
):
    post = db.query(Post).filter(Post.id == post_id).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")

    user_id = request.session.get("user_id")

    comments = (
        db.query(Comment)
        .filter(Comment.post_id == post_id)
        .order_by(Comment.created_at.asc())
        .all()
    )

    result = []
    for c in comments:
        my_liked    = False
        likes_count = 0
        if hasattr(c, "likes"):
            likes_count = len(c.likes)
            if user_id:
                my_liked = any(str(u.id) == str(user_id) for u in c.likes)

        result.append({
            "id":          c.id,
            "content":     c.content,
            "created_at":  c.created_at.isoformat() if c.created_at else None,
            "post_id":     c.post_id,
            "user_id":     str(c.user_id),
            "parent_id":   getattr(c, "parent_id", None),
            "likes_count": likes_count,
            "my_liked":    my_liked,
            "user": {
                "id":       str(c.user.id),
                "username": c.user.username,
                "profile": {
                    "avatar": c.user.profile.avatar if c.user.profile else None,
                } if c.user.profile else None,
            } if c.user else None,
        })

    return result


# ── POST add a comment ────────────────────────────────────
# URL: POST /api/comments/post/{post_id}
@router.post("/post/{post_id}")
def add_comment(
    post_id: int,
    comment_data: CommentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    post = db.query(Post).filter(Post.id == post_id).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")

    comment = Comment(
        content=comment_data.content,
        post_id=post_id,
        user_id=current_user.id,
        created_at=datetime.utcnow(),
        parent_id=getattr(comment_data, "parent_id", None),
    )
    db.add(comment)
    db.commit()
    db.refresh(comment)

    notify_user_id = post.author_id
    if getattr(comment_data, "parent_id", None):
        parent = db.query(Comment).filter(Comment.id == comment_data.parent_id).first()
        if parent:
            notify_user_id = parent.user_id

    if notify_user_id != current_user.id:
        notif_type = "reply" if getattr(comment_data, "parent_id", None) else "comment"
        db.add(Notification(
            receiver_id=notify_user_id,
            sender_id=current_user.id,
            type=notif_type,
            post_id=post_id
        ))
        db.commit()

    return {
        "id":          comment.id,
        "content":     comment.content,
        "created_at":  comment.created_at.isoformat(),
        "post_id":     comment.post_id,
        "user_id":     str(comment.user_id),
        "parent_id":   getattr(comment, "parent_id", None),
        "likes_count": 0,
        "my_liked":    False,
        "user": {
            "id":       str(current_user.id),
            "username": current_user.username,
            "profile": {
                "avatar": current_user.profile.avatar if current_user.profile else None,
            } if current_user.profile else None,
        },
    }


# ── PUT edit a comment ────────────────────────────────────
# URL: PUT /api/comments/{comment_id}
@router.put("/{comment_id}")
def edit_comment(
    comment_id: int,
    comment_data: CommentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    comment = db.query(Comment).filter(Comment.id == comment_id).first()
    if not comment:
        raise HTTPException(status_code=404, detail="Comment not found")
    if comment.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized")

    comment.content = comment_data.content
    db.commit()
    db.refresh(comment)

    return {
        "id":         comment.id,
        "content":    comment.content,
        "created_at": comment.created_at.isoformat() if comment.created_at else None,
        "post_id":    comment.post_id,
        "user_id":    str(comment.user_id),
        "parent_id":  getattr(comment, "parent_id", None),
        "user": {
            "id":       str(current_user.id),
            "username": current_user.username,
        }
    }


# ── DELETE a comment ──────────────────────────────────────
# URL: DELETE /api/comments/{comment_id}
@router.delete("/{comment_id}")
def delete_comment(
    comment_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    comment = db.query(Comment).filter(Comment.id == comment_id).first()
    if not comment:
        raise HTTPException(status_code=404, detail="Comment not found")
    if comment.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized")

    db.delete(comment)
    db.commit()
    return {"success": True, "message": "Comment deleted"}


# ── POST like / unlike a comment ─────────────────────────
# URL: POST /api/comments/{comment_id}/like
@router.post("/{comment_id}/like")
def like_comment(
    comment_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    comment = db.query(Comment).filter(Comment.id == comment_id).first()
    if not comment:
        raise HTTPException(status_code=404, detail="Comment not found")

    if hasattr(comment, "likes"):
        if current_user in comment.likes:
            comment.likes.remove(current_user)
            action = "unliked"
        else:
            comment.likes.append(current_user)
            if comment.user_id != current_user.id:
                db.add(Notification(
                    receiver_id=comment.user_id,
                    sender_id=current_user.id,
                    type="comment_like",
                    post_id=comment.post_id
                ))
            action = "liked"
        db.commit()
        db.refresh(comment)
        return {"action": action, "likes_count": len(comment.likes)}

    return {"action": "liked", "likes_count": 0}