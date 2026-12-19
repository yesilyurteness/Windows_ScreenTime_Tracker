"""All texts and formats of the dashboard in English and Turkish.

Pages never build dates, durations or percentages themselves.
"""

from datetime import date, datetime

from app.analytics.categories import CategoryProblem
from app.dashboard.settings import LANGUAGES

NO_VALUE = "–"

_EN = {
    "brand": "Screen Time",
    "local": "Local · Windows",
    "nav_screen": "Screen Time",
    "nav_reports": "Reports",
    "nav_system": "System history",
    "soon_title": "Coming soon",
    "soon_body": "This page is not available yet. Until then, the command line shows sessions:",
    "running": "Tracking",
    "stopped": "Stopped",
    "stopped_title": "The tracker is not running",
    "stopped_last": "Last record: {time}. Times after that are not counted.",
    "stopped_none": "Nothing has been recorded yet.",
    "stopped_start": "To start it again, run",
    "empty_day": "Nothing recorded for this day",
    "empty_week": "Nothing recorded for this week",
    "empty_current": "If the tracker is running, the first intervals appear here within a few "
    "minutes. Check it with this command:",
    "empty_past": "The tracker was not running at that time, or the computer was off. "
    "Check the tracker with this command:",
    "database_error": "The database cannot be read",
    "config_error": "The configuration cannot be read",
    "categories_error": "The category file contains an error. Its entries are ignored and the "
    "default categories are used.",
    "settings_error": "Language and theme cannot be saved, so they only apply until you close "
    "this tab.",
    "language": "Language",
    "view": "View",
    "day": "Day",
    "week": "Week",
    "previous_day": "Previous day",
    "next_day": "Next day",
    "previous_week": "Previous week",
    "next_week": "Next week",
    "to_dark": "Switch to dark mode",
    "to_light": "Switch to light mode",
    "summary": "Summary",
    "active_today": "Active today",
    "active_day": "Active that day",
    "active_this_week": "Active this week",
    "active_week": "Active that week",
    "switches": "App switches",
    "tracked": "Tracked",
    "daily_average": "Daily average",
    "strip_title": "How the day went",
    "strip_note": "Each block is a state, in time order",
    "estimated": "Intervals with an estimated end after an unexpected stop: {count}",
    "by_hour": "Active time by hour",
    "bars_this_week": "Active and idle time this week",
    "bars_week": "Active and idle time that week",
    "state_active": "Active",
    "state_idle": "Idle",
    "state_locked": "Locked",
    "state_asleep": "Asleep or off",
    "state_none": "No record",
    "categories_today": "Categories today",
    "categories_day": "Categories that day",
    "categories_this_week": "Categories this week",
    "categories_week": "Categories that week",
    "apps_today": "Most used today",
    "apps_day": "Most used that day",
    "apps_this_week": "Most used this week",
    "apps_week": "Most used that week",
    "no_active": "No active time recorded.",
    "other_apps": "Other apps ({count})",
    "other_apps_note": "Apps with less than 1 min of active time are combined in the last row.",
    "column_app": "App",
    "column_category": "Category",
    "column_active": "Active",
    "column_idle": "Idle",
    "column_hour": "Hour",
    "column_day": "Day",
    "column_top": "Main categories",
    "column_time": "Time",
    "column_state": "State",
    "column_duration": "Duration",
    "show_table": "Show as table",
    "show_chart": "Show as chart",
    "hint_bar": "Point at a bar or move to it with Tab to read its values.",
    "hint_block": "Point at a block or move to it with Tab to read it.",
    "today": "Today, {date}",
    "minutes_unit": "min",
    "hours_unit": "h",
    "problem_no_sections": "only the sections categories and names are allowed",
    "problem_unknown_section": "only the sections categories and names are allowed, "
    "found: {found}",
    "problem_unknown_category": "unknown category '{category}', use one of these: {allowed}",
    "problem_not_a_list": "'{category}' must be a list of process names",
    "problem_not_a_process_name": "'{value}' in '{category}' is not a process name",
    "problem_duplicate_process": "'{process}' is in more than one category",
    "problem_name_is_not_text": "the name of '{process}' must be text",
    "problem_no_entries": "'{section}' must contain entries such as 'name: value'",
    "problem_cannot_be_read": "the file cannot be read (error {number})",
    "problem_not_utf_8": "the file is not saved as UTF-8",
    "problem_not_yaml": "the file is not valid YAML",
    "problem_not_yaml_in_line": "the file is not valid YAML (line {line})",
    "empty_period": "Nothing recorded in this period",
    "period": "Period",
    "days": "{count} days",
    "total_active": "Total active",
    "change": "{change} against the previous {count} days",
    "no_change": "No active time in the previous {count} days",
    "average_note": "Days with records: {recorded} of {count}",
    "tracked_note": "Of signed-in time",
    "busiest_day": "Busiest day",
    "busiest_note": "{duration} active",
    "idle_share": "Idle share",
    "idle_note": "Of active and idle time",
    "per_day": "Active time per day",
    "average": "Average {duration}",
    "last_7_days": "Last 7 days",
    "column_share": "Share of the busiest day",
    "category_Development": "Development",
    "category_Browser": "Browser",
    "category_Chat and AI": "Chat and AI",
    "category_Media": "Media",
    "category_Other": "Other",
    "category_System": "System",
}

_TR = {
    "brand": "Ekran Süresi",
    "local": "Yerel · Windows",
    "nav_screen": "Ekran Süresi",
    "nav_reports": "Raporlar",
    "nav_system": "Sistem geçmişi",
    "soon_title": "Yakında",
    "soon_body": "Bu sayfa henüz hazır değil. O zamana kadar oturumları komut satırı gösterir:",
    "running": "Takip ediliyor",
    "stopped": "Durduruldu",
    "stopped_title": "Tracker çalışmıyor",
    "stopped_last": "Son kayıt: {time}. Sonraki süre sayılmıyor.",
    "stopped_none": "Henüz hiç kayıt yok.",
    "stopped_start": "Yeniden başlatmak için şunu çalıştır:",
    "empty_day": "Bu gün için kayıt yok",
    "empty_week": "Bu hafta için kayıt yok",
    "empty_current": "Tracker çalışıyorsa ilk aralıklar birkaç dakika içinde burada görünür. "
    "Durumunu bu komutla kontrol et:",
    "empty_past": "O sırada tracker çalışmıyordu ya da bilgisayar kapalıydı. "
    "Tracker'ın durumunu bu komutla kontrol et:",
    "database_error": "Veritabanı okunamıyor",
    "config_error": "Yapılandırma okunamıyor",
    "categories_error": "Kategori dosyasında hata var. Dosyadaki girdiler yok sayılıyor ve "
    "varsayılan kategoriler kullanılıyor.",
    "settings_error": "Dil ve tema kaydedilemiyor, bu yüzden yalnızca bu sekme kapanana kadar "
    "geçerli.",
    "language": "Dil",
    "view": "Görünüm",
    "day": "Gün",
    "week": "Hafta",
    "previous_day": "Önceki gün",
    "next_day": "Sonraki gün",
    "previous_week": "Önceki hafta",
    "next_week": "Sonraki hafta",
    "to_dark": "Koyu moda geç",
    "to_light": "Açık moda geç",
    "summary": "Özet",
    "active_today": "Bugün aktif",
    "active_day": "O gün aktif",
    "active_this_week": "Bu hafta aktif",
    "active_week": "O hafta aktif",
    "switches": "Uygulama geçişi",
    "tracked": "İzlenen",
    "daily_average": "Günlük ortalama",
    "strip_title": "Gün nasıl geçti",
    "strip_note": "Her blok bir durum, zaman sırasıyla",
    "estimated": "Beklenmedik durma nedeniyle bitişi tahmini olan aralık: {count}",
    "by_hour": "Saatlere göre aktif süre",
    "bars_this_week": "Bu hafta aktif ve boşta süre",
    "bars_week": "O hafta aktif ve boşta süre",
    "state_active": "Aktif",
    "state_idle": "Boşta",
    "state_locked": "Kilitli",
    "state_asleep": "Uyku veya kapalı",
    "state_none": "Kayıt yok",
    "categories_today": "Bugünün kategorileri",
    "categories_day": "O günün kategorileri",
    "categories_this_week": "Bu haftanın kategorileri",
    "categories_week": "O haftanın kategorileri",
    "apps_today": "Bugün en çok kullanılanlar",
    "apps_day": "O gün en çok kullanılanlar",
    "apps_this_week": "Bu hafta en çok kullanılanlar",
    "apps_week": "O hafta en çok kullanılanlar",
    "no_active": "Aktif süre kaydı yok.",
    "other_apps": "Diğer uygulamalar ({count})",
    "other_apps_note": "Aktif süresi 1 dakikanın altındaki uygulamalar son satırda toplanır.",
    "column_app": "Uygulama",
    "column_category": "Kategori",
    "column_active": "Aktif",
    "column_idle": "Boşta",
    "column_hour": "Saat",
    "column_day": "Gün",
    "column_top": "Başlıca kategoriler",
    "column_time": "Saat",
    "column_state": "Durum",
    "column_duration": "Süre",
    "show_table": "Tablo olarak göster",
    "show_chart": "Grafik olarak göster",
    "hint_bar": "Değerleri okumak için bir çubuğun üzerine gel ya da Tab ile seç.",
    "hint_block": "Okumak için bir bloğun üzerine gel ya da Tab ile seç.",
    "today": "Bugün, {date}",
    "minutes_unit": "dk",
    "hours_unit": "sa",
    "problem_no_sections": "yalnızca categories ve names bölümleri kullanılabilir",
    "problem_unknown_section": "yalnızca categories ve names bölümleri kullanılabilir, "
    "bulunan: {found}",
    "problem_unknown_category": "bilinmeyen kategori '{category}', şunlardan birini kullan: "
    "{allowed}",
    "problem_not_a_list": "'{category}' bir süreç adı listesi olmalı",
    "problem_not_a_process_name": "'{category}' içindeki '{value}' bir süreç adı değil",
    "problem_duplicate_process": "'{process}' birden fazla kategoride",
    "problem_name_is_not_text": "'{process}' için verilen ad metin olmalı",
    "problem_no_entries": "'{section}' bölümünde 'ad: değer' biçiminde girdiler olmalı",
    "problem_cannot_be_read": "dosya okunamıyor (hata {number})",
    "problem_not_utf_8": "dosya UTF-8 olarak kaydedilmemiş",
    "problem_not_yaml": "dosya geçerli bir YAML değil",
    "problem_not_yaml_in_line": "dosya geçerli bir YAML değil (satır {line})",
    "empty_period": "Bu dönem için kayıt yok",
    "period": "Dönem",
    "days": "{count} gün",
    "total_active": "Toplam aktif",
    "change": "Önceki {count} güne göre {change}",
    "no_change": "Önceki {count} günde aktif süre yok",
    "average_note": "Kaydı olan gün: {recorded} / {count}",
    "tracked_note": "Oturum açık sürenin",
    "busiest_day": "En yoğun gün",
    "busiest_note": "{duration} aktif",
    "idle_share": "Boşta oranı",
    "idle_note": "Aktif ve boşta sürenin",
    "per_day": "Günlük aktif süre",
    "average": "Ortalama {duration}",
    "last_7_days": "Son 7 gün",
    "column_share": "En yoğun güne oranı",
    "category_Development": "Geliştirme",
    "category_Browser": "Tarayıcı",
    "category_Chat and AI": "Sohbet ve YZ",
    "category_Media": "Medya",
    "category_Other": "Diğer",
    "category_System": "Sistem",
}

TEXTS = {"en": _EN, "tr": _TR}

_WEEKDAYS = {
    "en": ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"),
    "tr": ("Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"),
}
_MONTHS = {
    "en": "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(),
    "tr": "Oca Şub Mar Nis May Haz Tem Ağu Eyl Eki Kas Ara".split(),
}
_UNITS = {"en": ("h", "m"), "tr": (" sa", " dk")}


class Locale:
    def __init__(self, language: str) -> None:
        self.language = language
        self._texts = TEXTS[language]

    def text(self, key: str, **values: object) -> str:
        return self._texts[key].format(**values)

    def category(self, category: str) -> str:
        return self._texts[f"category_{category}"]

    def problem(self, problem: CategoryProblem) -> str:
        return f"{problem.file}: {self.text(f'problem_{problem.code}', **problem.values)}"

    def duration(self, seconds: float | None) -> str:
        """Whole minutes. Less than a minute is not shown as zero, as in the CLI reports.

        None means that there is no record, which is not the same as no time.
        """
        if seconds is None:
            return NO_VALUE
        hour, minute = _UNITS[self.language]
        if 0 < seconds < 60:
            return f"<1{minute}"
        hours, minutes = divmod(round(seconds / 60), 60)
        return f"{hours}{hour} {minutes:02}{minute}" if hours else f"{minutes}{minute}"

    def percent(self, share: float, at_most: bool = False) -> str:
        value = round(share * 100)
        limit = "≤" if at_most else ""
        return f"{limit}%{value}" if self.language == "tr" else f"{limit}{value}%"

    def change(self, share: float) -> str:
        sign = "+" if round(share * 100) > 0 else "−" if round(share * 100) < 0 else ""
        return sign + self.percent(abs(share))

    def tracked(self, covered: float, signed_in: float, uncertain: bool) -> str:
        """Share of the signed-in time in which the tracker ran, as in run.py --sessions."""
        if not signed_in:
            return NO_VALUE
        return self.percent(covered / signed_in, at_most=uncertain)

    def number(self, value: int) -> str:
        text = f"{value:,}"
        return text.replace(",", ".") if self.language == "tr" else text

    def weekday(self, day: date) -> str:
        return _WEEKDAYS[self.language][day.weekday()]

    def short_day(self, day: date, today: date) -> str:
        text = self.plain_day(day, today)
        weekday = self.weekday(day)
        return f"{text} {weekday}" if self.language == "tr" else f"{weekday} {text}"

    def plain_day(self, day: date, today: date) -> str:
        """Without the weekday, and with the year unless it is the current one."""
        return self._date(day, with_year=day.year != today.year)

    def day(self, day: date, today: date) -> str:
        text = self.short_day(day, today)
        return self.text("today", date=text) if day == today else text

    def week(self, first: date, last: date) -> str:
        if (first.year, first.month) == (last.year, last.month):
            return f"{first.day}–{self._date(last)}"
        return f"{self._date(first, first.year != last.year)} – {self._date(last)}"

    def clock(self, time: datetime) -> str:
        return f"{time.astimezone():%H:%M}"

    def moment(self, time: datetime, today: date) -> str:
        """The clock, with the day if it is not today."""
        day = time.astimezone().date()
        return self.clock(time) if day == today else f"{self.short_day(day, today)} {self.clock(time)}"

    def _date(self, day: date, with_year: bool = True) -> str:
        text = f"{day.day} {_MONTHS[self.language][day.month - 1]}"
        return f"{text} {day.year}" if with_year else text


__all__ = ["LANGUAGES", "TEXTS", "Locale"]
