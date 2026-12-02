"""
AttendanceChimp data model (HW3).

Six tables, matching app/docs/my-data-model.png:

    InstructorProfile  - the teachers (linked to a Django login account)
    StudentProfile     - the students (linked to a Django login account)
    Course             - a class, taught by exactly one instructor
    Enrollment         - which student is in which course (many-to-many link)
    Lecture            - one class meeting, belongs to one course
    QRCodeUpload       - a photo of a QR code uploaded by a student

Why separate Instructor and Student tables instead of one Users table?
Students and instructors store different information (students have a
student_id, instructors have a department), and a separate table means the
database itself stops a student from being set as a course's instructor.

Both profiles are linked one-to-one to Django's built-in User model, so every
student and instructor gets a login account (username, password, name, email)
for free instead of us rebuilding authentication.

Relationships (all made with foreign keys):
    InstructorProfile.user -> User            (one-to-one)
    StudentProfile.user    -> User            (one-to-one)
    Course.instructor  -> InstructorProfile   (one instructor, many courses)
    Enrollment.student -> StudentProfile      (one student, many enrollments)
    Enrollment.course  -> Course              (one course, many enrollments)
    Lecture.course     -> Course              (one course, many lectures)
    QRCodeUpload.student -> StudentProfile    (one student, many uploads)
    QRCodeUpload.lecture -> Lecture           (one lecture, many uploads; optional)
"""

import secrets
import string
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone


class InstructorProfile(models.Model):
    """A teacher who can be assigned to courses.

    Fields:
        user:       the teacher's Django login account (one-to-one). Name and
                    email live on the User. Deleting the User deletes the
                    profile (CASCADE).
        department: the teacher's department (optional).
    """

    user = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name="instructor_profile"
    )
    department = models.CharField(max_length=100, blank=True)

    def __str__(self):
        return self.user.get_full_name() or self.user.username


class StudentProfile(models.Model):
    """A student who can enroll in courses and upload QR code photos.

    Fields:
        user:       the student's Django login account (one-to-one). Name and
                    email live on the User. Deleting the User deletes the
                    profile (CASCADE).
        student_id: the school ID number (unique), used to tell students apart.
    """

    user = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name="student_profile"
    )
    student_id = models.CharField(max_length=20, unique=True)

    def __str__(self):
        return f"{self.user.get_full_name() or self.user.username} ({self.student_id})"


class Course(models.Model):
    """A class taught by exactly one instructor, meeting on some weekdays.

    Fields:
        name:       the course number, e.g. "DATA13600" (unique).
        instructor: who teaches it. on_delete=PROTECT means you cannot
                    delete an instructor who still has courses, so
                    courses are never lost by accident.
        mon..fri:   one True/False value per weekday; True means the course
                    meets that day. (No weekend fields: courses never meet then.)
        start_time: the time of day class starts (a time object, e.g. 10:30).
        end_time:   the time of day class ends (a time object, e.g. 11:50).
    """

    name = models.CharField(max_length=100, unique=True)
    instructor = models.ForeignKey(
        InstructorProfile, on_delete=models.PROTECT, related_name="courses"
    )
    mon = models.BooleanField(default=False)
    tue = models.BooleanField(default=False)
    wed = models.BooleanField(default=False)
    thu = models.BooleanField(default=False)
    fri = models.BooleanField(default=False)
    start_time = models.TimeField()
    end_time = models.TimeField()

    def meets_on_day(self, weekday):
        """Return True if the course meets on `weekday`.

        `weekday` is a number like Python's date.weekday():
        0 = Monday, 1 = Tuesday, ... 4 = Friday, 5 = Saturday, 6 = Sunday.
        Saturday and Sunday always return False.
        """
        days = [self.mon, self.tue, self.wed, self.thu, self.fri]
        return 0 <= weekday < len(days) and days[weekday]

    @property
    def meeting_schedule(self):
        """Readable schedule, e.g. "Mon/Wed 10:30-11:50"."""
        flags = zip(("Mon", "Tue", "Wed", "Thu", "Fri"), (self.mon, self.tue, self.wed, self.thu, self.fri))
        names = [label for label, meets in flags if meets]
        return f"{'/'.join(names)} {self.start_time:%H:%M}-{self.end_time:%H:%M}"

    def __str__(self):
        return self.name


class Enrollment(models.Model):
    """Links one student to one course (the many-to-many join table).

    A student can be in many courses and a course has many students, so we
    store one row per (student, course) pair. If the student or the course is
    deleted, their enrollment rows are deleted too (CASCADE).

    The unique constraint stops a student from enrolling in the same course
    twice, which keeps attendance counts correct.
    """

    student = models.ForeignKey(
        StudentProfile, on_delete=models.CASCADE, related_name="enrollments"
    )
    course = models.ForeignKey(
        Course, on_delete=models.CASCADE, related_name="enrollments"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["student", "course"], name="unique_student_course"
            )
        ]

    def __str__(self):
        return f"{self.student} in {self.course.name}"


def random_qr_identifier(length=16):
    """Return `length` random printable ASCII characters (letters and digits).

    Used as a lecture's QR identifier when the instructor does not supply one.
    `secrets` (not `random`) is used so identifiers cannot be predicted, which
    protects against students guessing a QR code for a lecture they skipped.
    """
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


class Lecture(models.Model):
    """One class meeting of a course.

    Fields:
        course:        which course this lecture belongs to. If the course is
                       deleted, its lectures are deleted too (CASCADE).
        date:          the day of the lecture.
        qr_identifier: a random, unique, hard-to-guess code (16 random letters and digits unless the instructor supplies the text) that is
                       shown on the lecture's QR code. Because it is random,
                       a student who skipped class cannot guess it. This is
                       the main protection against cheating.
    """

    course = models.ForeignKey(
        Course, on_delete=models.CASCADE, related_name="lectures"
    )
    date = models.DateField()
    qr_identifier = models.CharField(max_length=255, unique=True, default=random_qr_identifier)

    def __str__(self):
        return f"{self.course.name} on {self.date}"


class QRCodeUpload(models.Model):
    """A photo of a QR code uploaded by a student to prove attendance.

    Fields:
        student:     who uploaded it. Deleted with the student (CASCADE).
        lecture:     which lecture the photo is for. Optional (null=True)
                     because we may not know the lecture until the QR code is
                     read. If the lecture is deleted, the upload is kept and
                     this field becomes empty (SET_NULL).
        photo:       the uploaded image file.
        uploaded_at: the time of upload, set automatically. Used to check the
                     photo was sent during class (anti-cheating) and for
                     attendance analytics.
    """

    student = models.ForeignKey(
        StudentProfile, on_delete=models.CASCADE, related_name="qr_uploads"
    )
    lecture = models.ForeignKey(
        Lecture,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="qr_uploads",
    )
    photo = models.FileField(upload_to="qr_uploads/")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Upload by {self.student} at {self.uploaded_at}"


# ----------------------------------------------------------------------------
# Validation (HW6)
# ----------------------------------------------------------------------------

CHICAGO = ZoneInfo("America/Chicago")


def getUploadsForCourse(course):
    """Return the valid QRCodeUpload objects for a course, as a Python list.

    Input:
        course: the course number string, e.g. "DATA13600" (Course.name).

    An upload is valid when BOTH are true:
        a) it was made on a weekday when the course meets, and
        b) its time of day is between the course's start_time and end_time
           (both ends included).

    Timestamps are stored in UTC, but classes happen in Chicago, so every
    upload time is converted to Chicago time before it is checked. For a
    10:00-11:20 class, an upload at 10:30 Chicago time counts, while one at
    10:30 UTC (which is 5:30 or 4:30 in the morning in Chicago) does not.

    Uploads are found through the chain Upload -> Lecture -> Course, so uploads
    with no lecture, or for other courses, are left out. If no course has that
    number, the result is an empty list (no error).

    This lives in models.py (not views.py) because it never touches a request,
    and models.py must not import from views.py (that would be a circular import).
    """
    course_obj = Course.objects.filter(name=course).first()
    if course_obj is None:
        return []

    uploads = (
        QRCodeUpload.objects.filter(lecture__course=course_obj)
        .select_related("student__user", "lecture")
        .order_by("uploaded_at")
    )

    valid = []
    for upload in uploads:
        when = upload.uploaded_at
        if timezone.is_naive(when):
            when = when.replace(tzinfo=ZoneInfo("UTC"))  # stored times are UTC
        local = when.astimezone(CHICAGO)

        if not course_obj.meets_on_day(local.weekday()):
            continue
        if course_obj.start_time <= local.time() <= course_obj.end_time:
            valid.append(upload)
    return valid


def decodeQR(image):
    """Read the QR code in an image file and return its text, or None.

    Input:
        image: an open image file, such as request.FILES["imageUpload"] or
               open(path, "rb").

    Output:
        The text encoded in the QR code (a string), or None if the image has no
        readable QR code, the file is not an image, or the text is not UTF-8.
        It never raises an exception for bad images.

    The file is rewound afterwards (seek(0)) so the caller can still save it.
    Like getUploadsForCourse, this never touches a request, so it lives here.
    """
    # Imported here (not at the top of the file) so the rest of the app, and
    # makemigrations, still work on a computer where these libraries are missing.
    from PIL import Image
    from pyzbar.pyzbar import ZBarSymbol, decode

    try:
        codes = decode(Image.open(image), symbols=[ZBarSymbol.QRCODE])
        if not codes:
            return None
        return codes[0].data.decode("utf-8")
    except Exception:
        # not an image, a damaged image, or text that is not valid UTF-8
        return None
    finally:
        try:
            image.seek(0)
        except Exception:
            pass
