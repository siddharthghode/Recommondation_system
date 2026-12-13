from datetime import timedelta
from django.utils import timezone
from django.db import transaction, IntegrityError
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework_simplejwt.tokens import RefreshToken

from .serializers import (
    RequestOTPSerializer,
    VerifyOTPSerializer,
    RegisterSerializer,
    LoginSerializer,
    UserSerializer,
    NotificationSerializer
)
from .models import User, Notification, Department, EmailOTP
from .services.otp import request_otp, verify_otp, get_otp, get_otp_status


from django.core.cache import cache
from books.cache_utils import department_list_key, invalidate_user_recommendations, safe_cache_get, safe_cache_set

# --------------------
# Department List (Public for Registration)
# --------------------
class DepartmentListView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        cache_key = department_list_key()
        cached = safe_cache_get(cache_key)
        if cached is not None:
            return Response(cached)

        departments = Department.objects.all().order_by('name')
        data = [{"id": d.id, "name": d.name} for d in departments]
        safe_cache_set(cache_key, data, 86400)
        return Response(data)


# --------------------
# Get OTP Status
# --------------------
class GetOTPView(APIView):
    """
    Get current OTP status/details for a given email.
    Supports GET (with ?email=query_param) and POST (with {"email": "..."}).
    """
    permission_classes = [AllowAny]

    def get(self, request):
        email = request.query_params.get('email', '').strip().lower()
        if not email:
            return Response({'error': 'Email query parameter is required.'}, status=400)
        status_info = get_otp_status(email)
        return Response({'email': email, **status_info})

    def post(self, request):
        serializer = RequestOTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data['email']
        status_info = get_otp_status(email)
        return Response({'email': email, **status_info})


# --------------------
# Request OTP
# --------------------
class RequestOTPView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RequestOTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data['email']
        purpose = request.data.get('purpose', 'register')

        success, message = request_otp(email, purpose=purpose)
        if not success:
            return Response({'error': message}, status=400)

        return Response({'message': message})


# --------------------
# Verify OTP
# --------------------
class VerifyOTPView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = VerifyOTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data['email']
        otp = serializer.validated_data['otp']

        success, message, token = verify_otp(email, otp)
        if not success:
            return Response({'error': message}, status=400)

        return Response({
            'message': message,
            'verification_token': token,
            'email': email
        })


# --------------------
# Password Reset
# --------------------
class PasswordResetView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        email = (request.data.get('email') or '').strip().lower()
        token = request.data.get('verification_token')
        new_password = request.data.get('new_password')
        new_password_confirm = request.data.get('new_password_confirm')

        if not email or not token or not new_password:
            return Response({'error': 'Email, verification token, and new password are required.'}, status=400)

        if new_password != new_password_confirm:
            return Response({'error': 'Passwords do not match.'}, status=400)

        if len(new_password) < 4:
            return Response({'error': 'Password must be at least 4 characters.'}, status=400)

        otp_record = EmailOTP.objects.filter(
            email=email,
            verification_token=token,
            is_verified=True
        ).first()

        if not otp_record or (otp_record.verified_at and timezone.now() - otp_record.verified_at > timedelta(minutes=30)):
            return Response({'error': 'Invalid or expired verification session. Please request a new verification code.'}, status=400)

        user = User.objects.filter(email__iexact=email).first()
        if not user:
            return Response({'error': 'Account not found for this email address.'}, status=404)

        user.set_password(new_password)
        user.save()

        # Invalidate verification token
        EmailOTP.objects.filter(email=email).update(verification_token=None)

        return Response({'message': 'Password has been reset successfully. You can now log in.'})


# --------------------
# Student Registration
# --------------------
class RegisterView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        user = serializer.save()

        # Create tokens and add only safe claims to access token
        refresh = RefreshToken.for_user(user)
        access = refresh.access_token
        access['user_id'] = user.id
        access['email'] = user.email
        access['role'] = user.role
        approval_status = user.profile.approval_status if user.role == 'student' and hasattr(user, 'profile') else 'approved'
        access['approval_status'] = approval_status

        return Response({
            "access": str(access),
            "refresh": str(refresh),
            "role": user.role,
            "approval_status": approval_status,
            "message": "Registration submitted. Pending approval from department librarian." if approval_status == "pending" else "Registration successful.",
        }, status=201)


# --------------------
# Login (Student + Librarian + Admin)
# --------------------
class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data

        refresh = RefreshToken.for_user(user)
        access = refresh.access_token
        # include only safe, non-sensitive fields
        access['user_id'] = user.id
        access['email'] = user.email
        access['role'] = user.role
        approval_status = user.profile.approval_status if user.role == 'student' and hasattr(user, 'profile') else 'approved'
        access['approval_status'] = approval_status

        return Response({
            "access": str(access),
            "refresh": str(refresh),
            "role": user.role,
            "approval_status": approval_status,
        })


# --------------------
# Google OAuth Login & Registration
# --------------------
class GoogleConfigView(APIView):
    """Expose public Google OAuth Client ID configuration to the frontend."""
    permission_classes = [AllowAny]

    def get(self, request):
        from django.conf import settings

        client_id = (getattr(settings, 'GOOGLE_CLIENT_ID', '') or '').strip()
        # If comma-separated IDs are configured, expose the primary Web Client ID
        primary_client_id = client_id.split(',')[0].strip() if client_id else ''
        return Response({
            'enabled': bool(primary_client_id),
            'client_id': primary_client_id,
        })


class GoogleLoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        import json
        import urllib.parse
        import urllib.request
        from django.conf import settings
        from .models import User, Department

        expected_client_id = (getattr(settings, 'GOOGLE_CLIENT_ID', '') or '').strip()
        if not expected_client_id:
            return Response(
                {'error': 'Google OAuth is not configured on the server.'},
                status=503,
            )

        allowed_client_ids = [
            cid.strip() for cid in expected_client_id.split(',') if cid.strip()
        ]

        token = (
            request.data.get('credential')
            or request.data.get('id_token')
            or request.data.get('access_token')
        )
        if not token or not isinstance(token, str):
            return Response({'error': 'Google credential or token is required'}, status=400)

        # Extra registration metadata if provided by frontend
        req_department = request.data.get('department')
        req_year = request.data.get('year')

        google_user_info = None

        # 1. Try Google ID Token verification endpoint (GIS credential)
        try:
            query = urllib.parse.urlencode({'id_token': token})
            req_url = f"https://oauth2.googleapis.com/tokeninfo?{query}"
            req = urllib.request.Request(req_url, headers={'User-Agent': 'Django-Backend'})
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode('utf-8'))
                    iss = data.get('iss')
                    if 'email' in data and (not iss or iss in ('accounts.google.com', 'https://accounts.google.com')):
                        google_user_info = data
        except Exception:
            pass

        # 2. Fallback: Try Google Access Token tokeninfo endpoint (preserves aud/azp)
        if not google_user_info:
            try:
                query = urllib.parse.urlencode({'access_token': token})
                req_url = f"https://oauth2.googleapis.com/tokeninfo?{query}"
                req = urllib.request.Request(req_url, headers={'User-Agent': 'Django-Backend'})
                with urllib.request.urlopen(req, timeout=10) as resp:
                    if resp.status == 200:
                        data = json.loads(resp.read().decode('utf-8'))
                        if 'email' in data:
                            google_user_info = data
                            # Best-effort profile enrichment for given_name / family_name
                            try:
                                info_req = urllib.request.Request(
                                    "https://www.googleapis.com/oauth2/v3/userinfo",
                                    headers={
                                        'Authorization': f'Bearer {token}',
                                        'User-Agent': 'Django-Backend',
                                    },
                                )
                                with urllib.request.urlopen(info_req, timeout=5) as info_resp:
                                    if info_resp.status == 200:
                                        profile_data = json.loads(info_resp.read().decode('utf-8'))
                                        for k in ('given_name', 'family_name', 'name'):
                                            if profile_data.get(k) and not google_user_info.get(k):
                                                google_user_info[k] = profile_data[k]
                            except Exception:
                                pass
            except Exception:
                pass

        if not google_user_info or not google_user_info.get('email'):
            return Response({'error': 'Invalid or expired Google token. Please try again.'}, status=400)

        # Require verified Google email
        if str(google_user_info.get('email_verified', '')).lower() != 'true':
            return Response({'error': 'Google account email is not verified.'}, status=400)

        # Validate token audience matches configured client ID(s)
        aud = google_user_info.get('aud')
        azp = google_user_info.get('azp')
        if aud:
            if aud not in allowed_client_ids:
                return Response({'error': 'Google token audience mismatch.'}, status=400)
        elif azp:
            if azp not in allowed_client_ids:
                return Response({'error': 'Google token audience mismatch.'}, status=400)
        else:
            return Response({'error': 'Google token audience mismatch.'}, status=400)

        email = google_user_info.get('email', '').lower().strip()
        full_name = google_user_info.get('name', '').strip()
        first_name = google_user_info.get('given_name') or (full_name.split(' ')[0] if full_name else '')
        last_name = google_user_info.get('family_name') or (full_name.split(' ')[-1] if ' ' in full_name else '')

        with transaction.atomic():
            # Check if user with this email already exists (case-insensitive)
            user = User.objects.filter(email__iexact=email).first()

            if user and not user.is_active:
                return Response({'error': 'This account has been deactivated.'}, status=403)

            if not user:
                # Derive unique username from email prefix
                base_username = email.split('@')[0]
                username = base_username
                counter = 1
                while User.objects.filter(username=username).exists():
                    username = f"{base_username}_{counter}"
                    counter += 1

                # Only allow student role creation via public Google OAuth
                role = 'student'

                try:
                    user = User.objects.create(
                        username=username,
                        email=email,
                        first_name=first_name,
                        last_name=last_name,
                        role=role
                    )
                    user.set_unusable_password()
                    user.save()
                except IntegrityError:
                    # Concurrently created by a parallel request
                    user = User.objects.filter(email__iexact=email).first()

                # Configure student profile
                if user and hasattr(user, 'profile'):
                    profile = user.profile
                    if not profile.student_id or profile.student_id == username:
                        profile.student_id = f"G-{username}"

                    if req_department:
                        dept_obj, _ = Department.objects.get_or_create(name=req_department)
                        profile.department = dept_obj
                        user.department = dept_obj
                        user.save()

                    if req_year:
                        try:
                            profile.year = int(req_year)
                        except (ValueError, TypeError):
                            pass

                    profile.save()
            else:
                # Only fill missing profile details if provided
                if hasattr(user, 'profile') and (req_department or req_year):
                    profile = user.profile
                    updated = False
                    if req_department and not profile.department:
                        dept_obj, _ = Department.objects.get_or_create(name=req_department)
                        profile.department = dept_obj
                        user.department = dept_obj
                        user.save()
                        updated = True
                    if req_year and profile.year is None:
                        try:
                            profile.year = int(req_year)
                            updated = True
                        except (ValueError, TypeError):
                            pass
                    if updated:
                        profile.save()

        # Create JWT tokens
        refresh = RefreshToken.for_user(user)
        access = refresh.access_token
        access['user_id'] = user.id
        access['email'] = user.email
        access['role'] = user.role
        approval_status = user.profile.approval_status if user.role == 'student' and hasattr(user, 'profile') else 'approved'
        access['approval_status'] = approval_status

        return Response({
            "access": str(access),
            "refresh": str(refresh),
            "role": user.role,
            "username": user.username,
            "email": user.email,
            "approval_status": approval_status,
        })



# --------------------
# Current User Info
# --------------------
class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        serializer = UserSerializer(request.user)
        return Response(serializer.data)

    def put(self, request):
        user = request.user

        # Update User model fields
        for field in ('first_name', 'last_name', 'email'):
            if field in request.data:
                setattr(user, field, request.data[field])
        user.save()

        # Update UserProfile fields
        if hasattr(user, 'profile'):
            profile = user.profile
            if 'preferred_categories' in request.data:
                profile.preferred_categories = request.data['preferred_categories']
            if 'department' in request.data:
                dept_name = request.data['department']
                can_change_dept = user.is_staff or user.is_superuser or not profile.department or profile.approval_status == 'pending'
                if can_change_dept:
                    if dept_name:
                        dept_obj, _ = Department.objects.get_or_create(name=dept_name)
                        profile.department = dept_obj
                        user.department = dept_obj
                        user.save()
                    else:
                        profile.department = None
                        user.department = None
                        user.save()
            if 'year' in request.data:
                profile.year = request.data['year'] or None
            if 'student_id' in request.data:
                profile.student_id = request.data['student_id']
            profile.save()

        # Re-fetch from DB so serializer reflects saved state
        user.refresh_from_db()
        if hasattr(user, 'profile'):
            user.profile.refresh_from_db()

        # Invalidate cached recommendations as preferences / department may have changed
        user_dept = getattr(user, 'department', None) or getattr(getattr(user, 'profile', None), 'department', None)
        invalidate_user_recommendations(user.id, getattr(user_dept, 'id', 'all'))

        serializer = UserSerializer(user)
        return Response(serializer.data)


# --------------------
# Notification Views
# --------------------
class NotificationListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        is_read = request.query_params.get('is_read')
        notifications = Notification.objects.filter(user=request.user)
        
        if is_read is not None:
            is_read_bool = is_read.lower() in ('true', '1', 'yes')
            notifications = notifications.filter(is_read=is_read_bool)
        
        serializer = NotificationSerializer(notifications, many=True)
        return Response(serializer.data)


class MarkNotificationReadView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        notification_id = request.data.get('notification_id')
        if not notification_id:
            return Response({'error': 'notification_id is required'}, status=400)
        try:
            notification = Notification.objects.get(id=notification_id, user=request.user)
            notification.is_read = True
            notification.save()
            return Response({'message': 'Notification marked as read'})
        except Notification.DoesNotExist:
            return Response({'error': 'Notification not found'}, status=404)


class MarkAllNotificationsReadView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
        return Response({'message': 'All notifications marked as read'})
