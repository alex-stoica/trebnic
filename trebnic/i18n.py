"""Internationalization module - provides t("key") for translated strings.

All user-facing text must use t("key") to support multiple languages (EN/RO).
Add new translations to _TRANSLATIONS dict with both "en" and "ro" values.
"""
from typing import Dict

_current_language: str = "en"
 
LANGUAGES: Dict[str, Dict[str, str]] = {
    "en": {"name": "English", "flag": "🇺🇸", "code": "EN"},
    "ro": {"name": "Română", "flag": "🇷🇴", "code": "RO"},
}
 
_TRANSLATIONS: Dict[str, Dict[str, str]] = { 
    "score_level": {"en": "Level {level}", "ro": "Nivelul {level}"},
    "score_next_level": {"en": "{points} XP to level {level}", "ro": "Încă {points} XP până la nivelul {level}"},
    "score_balance": {"en": "Your score", "ro": "Scorul tău"},
    "score_breakdown": {"en": "Completed +{done} p\nTime worked +{effort} p\nFailed −{failed} p", "ro": "Finalizări +{done} p\nTimp lucrat +{effort} p\nEșecuri −{failed} p"},
    "score_rules": {"en": "1 p / 15 min initially estimated · 1 p / hour worked. Postponing reduces the completion reward by 10%, up to 50%. Failure deducts 90% of base points. Every 50 XP unlocks a level; failure penalties do not reduce XP.", "ro": "1 p / 15 min estimate inițial · 1 p / oră lucrată. Amânarea reduce recompensa cu 10%, până la 50%. Eșecul scade 90% din punctajul de bază. Fiecare 50 XP aduc un nivel; penalizările pentru eșec nu scad XP."},
    "score_mark_failed": {"en": "Mark as failed", "ro": "Marchează ca eșuat"},
    "score_failed": {"en": "Failed", "ro": "Eșuat"},
    "score_reopen": {"en": "Reopen task", "ro": "Redeschide taskul"},
    "score_fail_confirm": {"en": "Deduct {points} points? Points for recorded work are kept. A repeating task schedules its next occurrence. You can reopen this task from history to undo the failure.", "ro": "Scazi {points} puncte? Punctele pentru timpul lucrat rămân. Un task recurent programează următoarea apariție. Poți redeschide taskul din istoric pentru a anula eșecul."},
    "score_failed_saved": {"en": "Marked as failed. Recorded work is kept.", "ro": "Marcat ca eșuat. Timpul lucrat este păstrat."},
    "score_task_reward": {"en": "Completion: +{points} p · {count} postponements\nRecorded work: +1 p/hour. Moving a set deadline later or removing it counts as postponing. Initial scheduling does not.", "ro": "La finalizare: +{points} p · {count} amânări\nTimp lucrat: +1 p/oră. Mutarea unui termen mai târziu sau eliminarea lui contează ca amânare. Prima programare nu se penalizează."},
    "completion_duration": {"en": "How long did it take?", "ro": "Cât ți-a luat?"},
    "completion_without_time": {"en": "Without time", "ro": "Fără timp"},
    "completion_save_failed": {"en": "Could not finish saving. Retry; saved time will not be added twice.", "ro": "Salvarea nu s-a încheiat. Reîncearcă; timpul salvat nu va fi dublat."},
    "not_estimated": {"en": "Not estimated", "ro": "Neestimat"},
    "details_title": {"en": "What needs doing?", "ro": "Ce ai de făcut?"},
    "details_estimate": {"en": "Estimate (minutes)", "ro": "Estimare (minute)"},
    "details_estimate_hint": {"en": "Leave empty if you don't know yet.", "ro": "Lasă gol dacă nu știi încă."},
    "details_no_date": {"en": "No due date", "ro": "Fără termen"},
    "details_notes": {"en": "Task notes", "ro": "Notițele taskului"},
    "details_notes_hint": {"en": "Ideas, context, next steps…", "ro": "Idei, context, pașii următori…"},
    "details_repeat": {"en": "Repeat this task", "ro": "Repetă acest task"},
    "details_days": {"en": "Days", "ro": "Zile"},
    "details_weeks": {"en": "Weeks", "ro": "Săptămâni"},
    "details_months": {"en": "Months", "ro": "Luni"},
    "details_from_completion": {"en": "Count from completion", "ro": "Calculează de la finalizare"},
    "details_until": {"en": "Repeat until (optional)", "ro": "Repetă până la (opțional)"},
    "details_until_hint": {"en": "YYYY-MM-DD · empty means no end", "ro": "AAAA-LL-ZZ · gol înseamnă fără sfârșit"},
    "details_recurrence_hint": {"en": "Without a due date, the first occurrence is calculated when you save.", "ro": "Fără termen, prima apariție se calculează la salvare."},
    "details_worked": {"en": "Worked {time}", "ro": "Lucrat {time}"},
    "details_estimated": {"en": "Estimated {time}", "ro": "Estimat {time}"},
    "details_invalid_title": {"en": "Enter a title of 1–500 characters.", "ro": "Introdu un titlu de 1–500 de caractere."},
    "details_invalid_estimate": {"en": "Enter a positive duration up to 10080 minutes, or leave empty.", "ro": "Introdu o durată pozitivă de cel mult 10080 de minute sau lasă gol."},
    "details_invalid_project": {"en": "Choose an existing project.", "ro": "Alege un proiect existent."},
    "details_invalid_interval": {"en": "Enter a repeat interval from 1 to 1000.", "ro": "Introdu un interval de repetare între 1 și 1000."},
    "details_invalid_until": {"en": "Enter an end date on or after the first occurrence (YYYY-MM-DD).", "ro": "Introdu o dată de încheiere cel puțin egală cu prima apariție (AAAA-LL-ZZ)."},
    "details_save_failed": {"en": "Could not save. Your edits are still here; try again.", "ro": "Salvarea a eșuat. Modificările sunt aici; încearcă din nou."},
    "details_saved": {"en": "Task updated", "ro": "Task actualizat"},
    "clear_project_filter": {"en": "Clear project filter", "ro": "Șterge filtrul de proiect"},
    "timer_save_failed": {
        "en": "Timer could not save. Restart the app to recover saved time.",
        "ro": "Cronometrul nu a putut salva. Repornește aplicația pentru a recupera timpul salvat.",
    },
    "profile": {"en": "Profile", "ro": "Profil"},
    "user": {"en": "User", "ro": "Utilizator"},
    "tap_photo_to_change": {"en": "Tap photo to change", "ro": "Atinge fotografia pentru a schimba"},
    "account_age": {"en": "Account age", "ro": "Vârsta contului"},
    "since": {"en": "Since", "ro": "Din"},
    "tasks_completed": {"en": "Tasks completed", "ro": "Treburi finalizate"},
    "total": {"en": "total", "ro": "total"},
    "most_active_project": {"en": "Most active project", "ro": "Cel mai activ proiect"},
    "none": {"en": "None", "ro": "Niciunul"},
    "preferences": {"en": "Preferences", "ro": "Preferințe"},
    "default_estimated_time": {"en": "Default estimated time", "ro": "Timp estimat implicit"},
    "task_reminder_before_due": {"en": "Make some progress. Due {date}.", "ro": "E timp să mai avansezi. Termen: {date}."},
    "details_reminder_time": {"en": "Reminder time (optional)", "ro": "Ora reamintirii (opțional)"},
    "details_reminder_hint": {"en": "Select weekdays for weekly reminders, even without a deadline. Undated tasks at the same time share one notification. No days selected: due date only. Clear the time to disable.", "ro": "Alege zile pentru mementouri săptămânale, inclusiv fără termen. Taskurile fără termen la aceeași oră apar într-o singură notificare. Fără zile: doar la termen. Șterge ora pentru dezactivare."},
    "undated_reminder_title": {"en": "A little time for these? No deadline.", "ro": "Ai puțin timp pentru acestea? Fără grabă."},
    "details_invalid_reminder": {"en": "Enter a time such as 19:00.", "ro": "Introdu o oră precum 19:00."},
    "details_reminder_needs_date": {"en": "Without a deadline, select at least one reminder weekday.", "ro": "Fără termen, alege cel puțin o zi pentru reamintire."},
    "notifications": {"en": "Notifications", "ro": "Notificări"},
    "email_weekly_stats": {"en": "Email weekly stats", "ro": "Statistici săptămânale pe email"},
    "save_preferences": {"en": "Save preferences", "ro": "Salvează preferințele"},
    "preferences_saved": {"en": "Preferences saved", "ro": "Preferințe salvate"},
    "factory_reset": {"en": "Factory reset", "ro": "Resetare totală"},
    "factory_reset_title": {"en": "⚠️ Factory Reset", "ro": "⚠️ Resetare totală"},
    "cannot_be_undone": {"en": "This action cannot be undone!", "ro": "Această acțiune nu poate fi anulată!"},
    "all_data_deleted": {
        "en": "All your tasks, projects, and settings will be permanently deleted.",
        "ro": "Toate treburile, proiectele și setările tale vor fi șterse permanent.",
    },
    "reset_everything": {"en": "Reset everything", "ro": "Resetează totul"},
    "all_data_reset": {"en": "All data has been reset", "ro": "Toate datele au fost resetate"},
    "language": {"en": "Language", "ro": "Limbă"},
    "reset_defaults": {"en": "Reset defaults", "ro": "Resetează la valorile implicite"},

    # Common buttons
    "cancel": {"en": "Cancel", "ro": "Anulează"},
    "save": {"en": "Save", "ro": "Salvează"},
    "create": {"en": "Create", "ro": "Creează"},
    "delete": {"en": "Delete", "ro": "Șterge"},
    "edit": {"en": "Edit", "ro": "Editează"},
    "add": {"en": "Add", "ro": "Adaugă"},
    "close": {"en": "Close", "ro": "Închide"},
    "confirm": {"en": "Confirm", "ro": "Confirmă"},
    "yes": {"en": "Yes", "ro": "Da"},
    "no": {"en": "No", "ro": "Nu"},
    "back": {"en": "Back", "ro": "Înapoi"},
    "select": {"en": "Select", "ro": "Selectează"},

    # Project dialogs
    "edit_project": {"en": "Edit project", "ro": "Editează proiect"},
    "create_new_project": {"en": "Create new project", "ro": "Creează proiect nou"},
    "select_icon": {"en": "Select icon", "ro": "Selectează iconiță"},
    "select_color": {"en": "Select color", "ro": "Selectează culoare"},
    "delete_project": {"en": "Delete project", "ro": "Șterge proiect"},
    "icon_label": {"en": "Icon:", "ro": "Iconiță:"},
    "color_label": {"en": "Color:", "ro": "Culoare:"},
    "project_name": {"en": "Project name", "ro": "Numele proiectului"},
    "project_updated": {"en": "Project '{name}' updated", "ro": "Proiectul '{name}' a fost actualizat"},
    "project_created": {"en": "Project '{name}' created", "ro": "Proiectul '{name}' a fost creat"},
    "project_deleted": {
        "en": "Project '{name}' deleted ({count} tasks removed)",
        "ro": "Proiectul '{name}' a fost șters ({count} treburi eliminate)",
    },
    "delete_project_confirm": {
        "en": "Delete '{name}' and all its tasks?",
        "ro": "Ștergi '{name}' și toate treburile sale?",
    },

    # Navigation
    "inbox": {"en": "Draft", "ro": "La dospit"},
    "success_rate": {"en": "Success rate", "ro": "Rată de succes"},
    "closed_counts": {"en": "{done} completed · {failed} failed", "ro": "{done} rezolvate · {failed} eșuate"},
    "underestimated": {"en": "Underestimated", "ro": "Subestimate"},
    "overestimated": {"en": "Overestimated", "ro": "Supraestimate"},
    "estimate_gap": {"en": "{count} · {sign}{time} ({sign}{percent}%) on average", "ro": "{count} · {sign}{time} ({sign}{percent}%) în medie"},
    "estimate_sample": {"en": "{exact} exact out of {total} completions with an initial estimate and logged time.", "ro": "Estimări exacte · {exact}/{total} dintre treburile rezolvate cu estimare inițială și timp înregistrat."},
    "average_delay": {"en": "Average delay per completed task", "ro": "Întârziere medie pe treabă rezolvată"},
    "delay_value": {"en": "{days} days · {count} with dates", "ro": "{days} zile · {count} cu date cunoscute"},
    "delay_basis": {"en": "Calendar days past the final due date. Early and on-time completions count as zero.", "ro": "Zile calendaristice peste ultima scadență. Treburile rezolvate devreme sau la timp au zero zile întârziere."},
    "largest_completed": {"en": "Largest completed tasks", "ro": "Cele mai mari treburi rezolvate"},
    "largest_failed": {"en": "Largest failed tasks", "ro": "Cele mai mari treburi eșuate"},
    "largest_estimate": {"en": "Largest initial estimate", "ro": "Cea mai mare estimare inițială"},
    "most_work_logged": {"en": "Most time logged", "ro": "Cel mai mult timp lucrat"},
    "choose_project": {"en": "Choose project", "ro": "Alege proiectul"},
    "project_suggestion": {"en": "{name} · suggested", "ro": "{name} · sugerat"},
    "task_unit": {"en": "task", "ro": "treabă"},
    "task_with_estimate": {"en": "task with an estimate", "ro": "treabă cu estimare"},
    "color_blue": {"en": "Blue", "ro": "Albastru"},
    "color_lavender": {"en": "Lavender", "ro": "Lavandă"},
    "color_coral": {"en": "Coral", "ro": "Coral"},
    "color_mint": {"en": "Mint", "ro": "Mentă"},
    "color_periwinkle": {"en": "Periwinkle", "ro": "Albastru de brebenoc"},
    "color_sand": {"en": "Sand", "ro": "Nisipiu"},
    "color_silver": {"en": "Silver", "ro": "Argintiu"},
    "color_green": {"en": "Green", "ro": "Verde"},
    "color_orange": {"en": "Orange", "ro": "Portocaliu"},
    "color_purple": {"en": "Purple", "ro": "Violet"},
    "color_ruby": {"en": "Ruby red", "ro": "Roșu-rubiniu"},
    "color_ferrari_red": {"en": "Ferrari red", "ro": "Roșu Ferrari"},
    "color_mustard": {"en": "Mustard", "ro": "Muștar"},
    "color_openai_jade": {"en": "OpenAI jade green", "ro": "Verde-jad OpenAI"},
    "color_teal": {"en": "Teal", "ro": "Verde-albăstrui"},
    "color_pink": {"en": "Pink", "ro": "Roz"},
    "color_indigo": {"en": "Indigo", "ro": "Indigo"},
    "color_amber": {"en": "Amber", "ro": "Chihlimbar"},
    "color_cyan": {"en": "Cyan", "ro": "Cian"},
    "color_deep_orange": {"en": "Deep Orange", "ro": "Portocaliu închis"},
    "color_forest": {"en": "Forest", "ro": "Verde-pădure"},
    "color_brown": {"en": "Brown", "ro": "Maro"},
    "color_grey": {"en": "Grey", "ro": "Gri"},
    "color_lime": {"en": "Lime", "ro": "Verde-lămâie"},
    "color_yellow": {"en": "Yellow", "ro": "Galben"},
    "color_maroon": {"en": "Maroon", "ro": "Vișiniu"},
    "today": {"en": "Today", "ro": "Astăzi"},
    "tasks_nav": {"en": "Tasks", "ro": "Treburi"},
    "next": {"en": "Upcoming", "ro": "Viitoare"},
    "calendar": {"en": "Calendar", "ro": "Calendar"},
    "upcoming": {"en": "Upcoming", "ro": "Viitoare"},
    "notes": {"en": "Notes", "ro": "Notițe"},
    "projects": {"en": "Projects", "ro": "Proiecte"},
    "create_new_project": {"en": "Create new project", "ro": "Creează un proiect nou"},

    # Stats page
    "statistics": {"en": "Statistics", "ro": "Statistici"},
    "tasks_completed_stat": {"en": "Tasks completed", "ro": "Treburi finalizate"},
    "pending": {"en": "pending", "ro": "în așteptare"},
    "time_tracked": {"en": "Time tracked", "ro": "Timp înregistrat"},
    "tasks_with_estimates": {"en": "tasks with estimates", "ro": "treburi cu estimare"},
    "estimation_accuracy": {"en": "Estimation accuracy", "ro": "Acuratețea estimării"},
    "taking_longer": {"en": "Taking longer than estimated", "ro": "Durează mai mult decât ai estimat"},
    "faster_than_estimated": {"en": "Faster than estimated", "ro": "Mai rapid decât estimat"},
    "on_target": {"en": "On target", "ro": "Conform estimării"},
    "no_data_yet": {"en": "No data yet", "ro": "Încă nu există date"},
    "longest_streak": {"en": "Longest streak", "ro": "Cea mai lungă serie"},
    "best_consecutive_run": {"en": "Best consecutive run", "ro": "Cea mai bună serie consecutivă"},
    "days": {"en": "days", "ro": "zile"},
    "day": {"en": "day", "ro": "zi"},
    "weekly_time": {"en": "Weekly time", "ro": "Timp săptămânal"},
    "tracked": {"en": "Tracked", "ro": "Înregistrat"},
    "est_done": {"en": "Est. done", "ro": "Est. finalizat"},
    "est_pending": {"en": "Est. pending", "ro": "Est. în aștept."},
    "estimated": {"en": "Estimated", "ro": "Estimat"},
    "previous_week": {"en": "Previous week", "ro": "Săptămâna anterioară"},
    "next_week": {"en": "Next week", "ro": "Săptămâna următoare"},
    "by_project": {"en": "By project", "ro": "Pe proiecte"},
    "tasks": {"en": "tasks", "ro": "treburi"},
    "complete": {"en": "complete", "ro": "finalizat"},
    "no_project_data": {"en": "No project data yet", "ro": "Încă nu există date despre proiecte"},
    "export_data": {"en": "Export data", "ro": "Exportă date"},
    "export_to_json": {"en": "Export to JSON", "ro": "Exportă în JSON"},
    "export_statistics": {"en": "Export statistics", "ro": "Exportă statistici"},
    "exported_to": {"en": "Exported to", "ro": "Exportat în"},
    "export_failed": {"en": "Export failed", "ro": "Exportul a eșuat"},
    "import_data": {"en": "Import data", "ro": "Importă date"},
    "import_from_json": {"en": "Import from JSON", "ro": "Importă din JSON"},
    "import_success": {"en": "Data imported successfully", "ro": "Datele au fost importate cu succes"},
    "import_failed": {"en": "Import failed", "ro": "Importul a eșuat"},
    "import_confirm_title": {"en": "Import data", "ro": "Importă date"},
    "import_confirm_body": {
        "en": "This will replace all existing data. Are you sure?",
        "ro": "Toate datele existente vor fi înlocuite. Ești sigur?",
    },
    "data_management": {"en": "Data management", "ro": "Gestionarea datelor"},
    "tooltip_tracked": {"en": "Tracked", "ro": "Înregistrat"},
    "tooltip_est_pending": {"en": "Est. pending", "ro": "Est. nefinalizat"},
    "tooltip_est_done": {"en": "Est. done", "ro": "Est. finalizat"},

    # Help page
    "how_to_use": {"en": "How to use Trebnic", "ro": "Cum să folosești Trebnic"},
    "privacy_first_title": {"en": "Privacy-first task manager", "ro": "Manager de treburi cu confidențialitate"},
    "privacy_first_desc": {
        "en": (
            "Trebnic is built with your privacy at its core. All your data stays on your device - "
            "we never collect, track, or share any of your information. No accounts, no cloud sync, "
            "no analytics. Your tasks, your device, your privacy."
        ),
        "ro": (
            "Trebnic este construit cu confidențialitatea ta în centru. Toate datele tale rămân "
            "pe dispozitivul tău - nu colectăm, nu urmărim, nu partajăm niciodată informațiile tale. "
            "Fără conturi, fără sincronizare în cloud, fără analize. Treburile tale, dispozitivul "
            "tău, confidențialitatea ta."
        ),
    },
    "works_offline": {"en": "Works offline", "ro": "Funcționează offline"},
    "optional_encryption": {"en": "Optional encryption", "ro": "Criptare opțională"},
    "no_tracking": {"en": "No tracking", "ro": "Fără urmărire"},
    "tasks_section": {"en": "Tasks", "ro": "Treburi"},
    "tasks_help_1": {
        "en": "Type in the box and press send to create a task. Tap a task's checkbox to "
              "mark it complete. Tap the play icon to start its timer.",
        "ro": "Scrie în casetă și apasă trimite pentru a crea o treabă. Apasă căsuța unei "
              "treburi pentru a o marca finalizată. Apasă iconița play pentru a porni cronometrul.",
    },
    "tasks_help_2": {
        "en": (
            "Tap the menu icon (⋯) on a task for more options: rename, reschedule, "
            "configure recurrence, view time stats, or delete."
        ),
        "ro": (
            "Apasă iconița de meniu (⋯) pe o treabă pentru mai multe opțiuni: redenumire, "
            "reprogramare, configurare recurență, vizualizare statistici timp, sau ștergere."
        ),
    },
    "projects_section": {"en": "Projects", "ro": "Proiecte"},
    "projects_help_1": {
        "en": "Use the sidebar to organize tasks into projects. Tap a project to filter tasks. "
              "Create new projects from the sidebar menu. Each project can have its own icon and color.",
        "ro": (
            "Folosește bara laterală pentru a organiza treburile în proiecte. Apasă un proiect "
            "pentru a filtra treburile. Creează proiecte noi din meniul barei laterale. Fiecare "
            "proiect poate avea propria iconiță și culoare."
        ),
    },
    "projects_help_2": {
        "en": "Project filtering combines with your current view. For example, selecting 'Today' in the "
              "navigation and then a project shows only today's tasks from that project. This lets you "
              "focus on what matters right now.",
        "ro": "Filtrarea pe proiecte se combină cu vizualizarea curentă. De exemplu, selectând 'Astăzi' în "
              "navigare și apoi un proiect arată doar treburile de azi din acel proiect. Astfel te poți "
              "concentra pe ce contează acum.",
    },
    "time_tracking_section": {"en": "Time tracking", "ro": "Înregistrarea timpului"},
    "time_tracking_help_1": {
        "en": "Tap play beside a task to start tracking time, including short sessions.",
        "ro": "Apasă play lângă o treabă pentru a înregistra timpul, inclusiv sesiunile scurte.",
    },
    "time_tracking_help_2": {
        "en": "The header shows your active task and elapsed time. Use its stop button to save. Only one timer runs at a time.",
        "ro": "Antetul arată treaba activă și timpul scurs. Folosește butonul de oprire pentru a salva. Rulează un singur cronometru.",
    },
    "time_tracking_help_3": {
        "en": "View your time history for any task from the task menu. All time entries are stored locally "
              "and can be used to understand how you spend your time.",
        "ro": "Vezi istoricul timpului pentru orice treabă din meniul ei. Toate înregistrările de timp sunt "
              "stocate local și pot fi folosite pentru a înțelege cum îți petreci timpul.",
    },
    "recurring_section": {"en": "Recurring tasks", "ro": "Treburi recurente"},
    "recurring_help_1": {
        "en": "Set tasks to repeat automatically. From the task menu, select 'Recurrence' to configure "
              "how often the task should repeat.",
        "ro": "Setează treburile să se repete automat. Din meniul trebii, selectează 'Recurență' pentru a configura "
              "cât de des să se repete treaba.",
    },
    "recurring_help_2": {
        "en": "Choose from daily, weekly, or monthly intervals. For example: every 2 days, every week, "
              "or every 3 months. You can also select specific days of the week for weekly recurrence.",
        "ro": (
            "Alege între intervale zilnice, săptămânale sau lunare. De exemplu: la fiecare 2 zile, "
            "în fiecare săptămână, sau la fiecare 3 luni. Poți selecta și zile specifice ale "
            "săptămânii pentru recurența săptămânală."
        ),
    },
    "recurring_help_3": {
        "en": "When you complete a recurring task, it automatically reschedules to the next occurrence. "
              "The next due date is calculated based on your recurrence settings, ensuring you never "
              "miss a repeated task.",
        "ro": "Când finalizezi o treabă recurentă, aceasta se reprogramează automat la următoarea apariție. "
              "Data limită următoare este calculată pe baza recurenței, asigurându-te că nu "
              "ratezi niciodată o treabă repetitivă.",
    },
    "calendar_section": {"en": "Calendar view", "ro": "Vizualizare calendar"},
    "calendar_help_1": {
        "en": "View tasks organized by week. Use the arrow buttons to navigate between weeks. "
              "Tasks are shown on their due dates, helping you plan ahead.",
        "ro": (
            "Vezi treburile organizate pe săptămâni. Folosește butoanele săgeată pentru a "
            "naviga între săptămâni. Treburile sunt afișate la datele lor limită, ajutându-te să "
            "planifici din timp."
        ),
    },
    "security_section": {"en": "Security and encryption", "ro": "Securitate și criptare"},
    "security_help_1": {
        "en": "For extra privacy, enable encryption in Settings to protect sensitive data with a "
              "master password. Task titles, daily notes, and project names are encrypted using AES-256-GCM.",
        "ro": (
            "Pentru confidențialitate suplimentară, activează criptarea în Setări pentru a proteja "
            "datele sensibile cu o parolă principală. Titlurile treburilor, notițele zilnice și numele "
            "proiectelor sunt criptate folosind AES-256-GCM."
        ),
    },
    "security_help_2": {
        "en": "Your master password never leaves your device and is never stored - only a verification "
              "hash is kept to confirm you entered the correct password. On supported devices, use "
              "fingerprint or face unlock for convenient access.",
        "ro": (
            "Parola ta principală nu părăsește niciodată dispozitivul și nu este stocată - doar un "
            "hash de verificare este păstrat pentru a confirma că ai introdus parola corectă. Pe "
            "dispozitivele compatibile, folosește amprenta sau deblocarea facială pentru acces "
            "convenabil."
        ),
    },
    "feedback_link": {
        "en": "Have feedback or want to support Trebnic?",
        "ro": "Ai feedback sau vrei să susții Trebnic?",
    },
    "motivational_footer": {
        "en": "Don't be NETrebnic - be Trebnic and get your tasks done!",
        "ro": "Nu fi NETrebnic - fii Trebnic și termină-ți treburile!",
    },

    # Feedback page
    "feedback_and_support": {"en": "Feedback and support", "ro": "Feedback și suport"},
    "support_trebnic": {"en": "Support Trebnic", "ro": "Susține Trebnic"},
    "support_desc_1": {
        "en": "Trebnic is designed to be free, private, and offline-first. We don't track you or sell your data.",
        "ro": "Trebnic este conceput să fie gratuit, privat și offline-first. Nu te urmărim și nu vindem datele tale.",
    },
    "support_desc_2": {
        "en": "Development and maintenance costs are supported by users like you. "
              "If you find this app useful, please consider making a donation.",
        "ro": "Costurile de dezvoltare și întreținere sunt susținute de utilizatori ca tine. "
              "Dacă îți este utilă aplicația, te rugăm să iei în calcul o donație.",
    },
    "make_donation": {"en": "Make a donation", "ro": "Fă o donație"},
    "category": {"en": "Category", "ro": "Categorie"},
    "issue": {"en": "Issue", "ro": "Problemă"},
    "feature_request": {"en": "Feature request", "ro": "Funcționalitate nouă"},
    "other": {"en": "Other", "ro": "Altele"},
    "message": {"en": "Message", "ro": "Mesaj"},
    "message_hint": {
        "en": "Describe the issue or feature request...",
        "ro": "Descrie problema sau cererea de funcționalitate...",
    },
    "send_feedback": {"en": "Send feedback", "ro": "Trimite feedback"},
    "found_bug": {"en": "Found a bug? Have an idea? Let us know!", "ro": "Ai găsit un bug? Ai o idee? Spune-ne!"},
    "feedback_sent": {"en": "Feedback sent, thank you!", "ro": "Feedback trimis, mulțumim!"},
    "feedback_failed": {"en": "Failed", "ro": "Eșuat"},
    "error_generic": {"en": "Error: {error}", "ro": "Eroare: {error}"},
    "network_error": {"en": "Network error", "ro": "Eroare de rețea"},
    "please_enter_message": {"en": "Please enter a message", "ro": "Te rugăm să introduci un mesaj"},
    "sending_feedback": {"en": "Sending feedback...", "ro": "Se trimite feedback..."},
    "feedback_not_configured": {
        "en": "Feedback not configured. Set up your API key below.",
        "ro": "Feedback neconfigurat. Configurează cheia API mai jos.",
    },
    "email_config": {"en": "Email configuration", "ro": "Configurare email"},
    "email_config_desc": {
        "en": "Configure your Resend API key to enable feedback",
        "ro": "Configurează cheia API Resend pentru a activa feedback-ul",
    },
    "resend_api_key": {"en": "Resend API key", "ro": "Cheie API Resend"},
    "feedback_email_label": {"en": "Feedback email", "ro": "Email feedback"},
    "config_saved": {"en": "Configuration saved", "ro": "Configurare salvată"},
    "configured": {"en": "Configured", "ro": "Configurat"},
    "not_configured": {"en": "Not configured", "ro": "Neconfigurat"},
    "need_help_link": {
        "en": "Need help using Trebnic? View the guide",
        "ro": "Ai nevoie de ajutor cu Trebnic? Vezi ghidul",
    },

    # Task view
    "all_caught_up": {"en": "All caught up!", "ro": "Totul la zi!"},
    "enjoy_your_day": {"en": "Enjoy your day!", "ro": "Bucură-te de ziua ta!"},
    "inbox_empty": {"en": "No drafts", "ro": "Nicio ciornă"},
    "inbox_empty_hint": {"en": "Tasks without a due date land here", "ro": "Treburile fără dată limită ajung aici"},
    "project_empty": {"en": "No tasks in this project", "ro": "Nicio treabă în acest proiect"},
    "project_empty_hint": {"en": "Add a task and assign it here", "ro": "Adaugă o treabă și atribuie-o aici"},
    "add_details": {"en": "Add details", "ro": "Detalii"},
    "add_details_tooltip": {
        "en": "Click to add tags, due date, and more",
        "ro": "Click pentru a adăuga etichete, dată limită și altele",
    },
    "add_new_task": {"en": "Add a new task...", "ro": "Pune o treabă nouă..."},
    "estimated_time": {"en": "Estimated time", "ro": "Timp estimat"},
    "time_range_hint": {"en": "5 min - 8 hrs 20 min", "ro": "5 min - 8 ore 20 min"},
    "task_details": {"en": "Task details", "ro": "Detalii treabă"},
    "section_today": {"en": "TODAY", "ro": "ASTĂZI"},
    "section_inbox": {"en": "DRAFT", "ro": "LA DOSPIT"},
    "section_upcoming": {"en": "UPCOMING", "ro": "VIITOARE"},
    "section_next": {"en": "UPCOMING", "ro": "VIITOARE"},
    "section_tasks": {"en": "TASKS", "ro": "TREBURI"},
    "section_done": {"en": "HISTORY", "ro": "ISTORIC"},
    "section_overdue": {"en": "OVERDUE", "ro": "RESTANTE"},
    "section_overdue_count": {"en": "OVERDUE ({count})", "ro": "RESTANTE ({count})"},

    # Calendar view
    "day_mon": {"en": "Mon", "ro": "Lun"},
    "day_tue": {"en": "Tue", "ro": "Mar"},
    "day_wed": {"en": "Wed", "ro": "Mie"},
    "day_thu": {"en": "Thu", "ro": "Joi"},
    "day_fri": {"en": "Fri", "ro": "Vin"},
    "day_sat": {"en": "Sat", "ro": "Sâm"},
    "day_sun": {"en": "Sun", "ro": "Dum"},

    # Time entries view
    "today_label": {"en": "Today", "ro": "Astăzi"},
    "yesterday_label": {"en": "Yesterday", "ro": "Ieri"},
    "cannot_edit_running": {"en": "Cannot edit a running timer", "ro": "Nu poți edita un cronometru în curs"},
    "end_time": {"en": "End time", "ro": "Ora de sfârșit"},
    "time_entry_updated": {"en": "Time entry updated", "ro": "Înregistrare actualizată"},
    "edit_time_entry": {"en": "Edit time entry", "ro": "Editează înregistrarea"},
    "add_time_entry": {"en": "Add time entry", "ro": "Adaugă înregistrare"},
    "time_entry_added": {"en": "Time entry added", "ro": "Înregistrare adăugată"},
    "start_label": {"en": "Start", "ro": "Început"},
    "end_label": {"en": "End", "ro": "Sfârșit"},
    "duration": {"en": "Duration", "ro": "Durată"},
    "end_after_start": {"en": "End must be after start", "ro": "Sfârșitul trebuie să fie după început"},
    "no_future_time": {"en": "Cannot log future time", "ro": "Nu poți înregistra timp viitor"},
    "stop_timer_to_edit": {
        "en": "Stop the timer before editing this entry",
        "ro": "Oprește cronometrul înainte de a edita această înregistrare",
    },
    "log_time": {"en": "Log time", "ro": "Înregistrează timp"},
    "log_time_for": {"en": "Log time for a task", "ro": "Înregistrează timp pentru o treabă"},
    "select_task": {"en": "Select a task", "ro": "Alege o treabă"},
    "completion_date": {"en": "Completion date", "ro": "Data finalizării"},
    "set_completion_date": {"en": "Set completion date", "ro": "Setează data finalizării"},
    "no_completion_date": {"en": "No completion date recorded", "ro": "Nicio dată de finalizare înregistrată"},
    "missing_completion_date": {"en": "Missing completion date", "ro": "Fără dată de finalizare"},
    "no_tasks": {"en": "No tasks yet", "ro": "Încă nicio treabă"},
    "set_estimate": {"en": "Set estimate", "ro": "Setează estimarea"},
    "quick_due": {"en": "Due", "ro": "Scadent"},
    "quick_project": {"en": "Project", "ro": "Proiect"},
    "estimate_updated": {"en": "Estimate updated", "ro": "Estimare actualizată"},
    "search": {"en": "Search", "ro": "Caută"},
    "delete_task_title": {"en": "Delete task?", "ro": "Ștergi treaba?"},
    "delete_task_confirm": {
        "en": "Delete \"{title}\" and all its tracked time? This cannot be undone.",
        "ro": "Ștergi „{title}” și tot timpul înregistrat? Această acțiune nu poate fi anulată.",
    },
    "delete_entry_confirm": {
        "en": "Delete this time entry? This cannot be undone.",
        "ro": "Ștergi această înregistrare de timp? Această acțiune nu poate fi anulată.",
    },
    "now": {"en": "Now", "ro": "Acum"},
    "no_project": {"en": "No project", "ro": "Fără proiect"},
    "click_to_edit": {"en": "Click to edit", "ro": "Click pentru a edita"},
    "delete_entry": {"en": "Delete entry", "ro": "Șterge înregistrarea"},
    "work_time": {"en": "Work time", "ro": "Timp de lucru"},
    "break_time": {"en": "Break time", "ro": "Timp de pauză"},
    "efficiency": {"en": "Efficiency", "ro": "Eficiență"},
    "break_label": {"en": "Break", "ro": "Pauză"},
    "no_time_entries": {"en": "No time entries yet", "ro": "Încă nu există înregistrări de timp"},
    "start_timer_hint": {
        "en": "Start a timer, or add time manually with the button above",
        "ro": "Pornește un cronometru sau adaugă timp manual cu butonul de mai sus",
    },
    "time_entries_title": {"en": "Time entries", "ro": "Înregistrări de timp"},
    "total_label": {"en": "Total", "ro": "Total"},
    "click_duration_hint": {"en": "Click duration to edit", "ro": "Click pe durată pentru a edita"},
    "unknown_task": {"en": "Unknown task", "ro": "Treabă necunoscută"},
    "entry_singular": {"en": "entry", "ro": "înregistrare"},
    "entries_plural": {"en": "entries", "ro": "înregistrări"},
    "break_singular": {"en": "break", "ro": "pauză"},
    "breaks_plural": {"en": "breaks", "ro": "pauze"},
    "time_entry_deleted": {"en": "Time entry deleted", "ro": "Înregistrare de timp ștearsă"},

    # Profile
    "select_profile_photo": {"en": "Select profile photo", "ro": "Selectează fotografia de profil"},

    # Menu
    "menu_stats": {"en": "Stats", "ro": "Statistici"},
    "menu_encryption": {"en": "Encryption", "ro": "Criptare"},
    "menu_help": {"en": "Help", "ro": "Ajutor"},
    "menu_logout": {"en": "Logout", "ro": "Deconectare"},

    # Auth dialogs
    "encryption_settings": {"en": "Encryption settings", "ro": "Setări de criptare"},
    "encryption_enabled": {"en": "Encryption is enabled", "ro": "Criptarea este activată"},
    "encryption_not_enabled": {"en": "Encryption is not enabled", "ro": "Criptarea nu este activată"},
    "encryption_not_enabled_desc": {
        "en": "Enable encryption to protect your tasks, daily notes, and project names with a master password.",
        "ro": (
            "Activează criptarea pentru a-ți proteja treburile, notițele zilnice și numele proiectelor "
            "cu o parolă principală."
        ),
    },
    "set_up_encryption": {"en": "Set up encryption", "ro": "Configurează criptarea"},
    "change_password": {"en": "Change password", "ro": "Schimbă parola"},
    "update_master_password": {"en": "Update your master password", "ro": "Actualizează parola principală"},
    "biometric_unlock": {"en": "Biometric unlock", "ro": "Deblocare biometrică"},
    "biometric_unlock_desc": {
        "en": "Use Face ID / Touch ID / fingerprint",
        "ro": "Folosește Face ID / Touch ID / amprentă",
    },
    "disable_encryption": {"en": "Disable encryption", "ro": "Dezactivează criptarea"},
    "disable_encryption_warning": {
        "en": "This will permanently remove encryption from all your data.",
        "ro": "Aceasta va elimina permanent criptarea de pe toate datele tale.",
    },
    "disable_encryption_desc": {
        "en": "Your data will be decrypted and stored as plain text. Enter your master password to confirm.",
        "ro": "Datele tale vor fi decriptate și stocate ca text simplu. Introdu parola principală pentru a confirma.",
    },
    "enter_password_to_confirm": {
        "en": "Enter password to confirm",
        "ro": "Introdu parola pentru a confirma",
    },
    "encryption_disabled": {
        "en": "Encryption has been disabled",
        "ro": "Criptarea a fost dezactivată",
    },
    "create_password": {"en": "Create password", "ro": "Creează parola"},
    "choose_strong_password": {"en": "Choose a strong password", "ro": "Alege o parolă puternică"},
    "confirm_password": {"en": "Confirm password", "ro": "Confirmă parola"},
    "enter_password_again": {"en": "Enter password again", "ro": "Introdu parola din nou"},
    "protect_data_with_encryption": {
        "en": "Protect your data with encryption",
        "ro": "Protejează-ți datele cu criptare",
    },
    "master_password_desc": {
        "en": "Your master password encrypts all sensitive data. It's never stored - only you know it.",
        "ro": "Parola ta principală criptează toate datele sensibile. Nu este stocată niciodată - doar tu o știi.",
    },
    "password_forget_warning": {
        "en": "If you forget this password, your data cannot be recovered!",
        "ro": "Dacă uiți această parolă, datele tale nu pot fi recuperate!",
    },
    "skip_for_now": {"en": "Skip for now", "ro": "Sari peste"},
    "enable_encryption": {"en": "Enable encryption", "ro": "Activează criptarea"},
    "passwords_do_not_match": {"en": "Passwords do not match", "ro": "Parolele nu se potrivesc"},
    "setup_failed": {"en": "Setup failed", "ro": "Configurarea a eșuat"},
    "password_min_length": {
        "en": "Password must be at least {length} characters",
        "ro": "Parola trebuie să aibă cel puțin {length} caractere",
    },
    "password_max_length": {
        "en": "Password must be at most {length} characters",
        "ro": "Parola trebuie să aibă cel mult {length} caractere",
    },
    "password_needs_uppercase": {
        "en": "Password must contain at least one uppercase letter",
        "ro": "Parola trebuie să conțină cel puțin o literă mare",
    },
    "password_needs_lowercase": {
        "en": "Password must contain at least one lowercase letter",
        "ro": "Parola trebuie să conțină cel puțin o literă mică",
    },
    "password_needs_digit": {
        "en": "Password must contain at least one digit",
        "ro": "Parola trebuie să conțină cel puțin o cifră",
    },
    "master_password": {"en": "Master password", "ro": "Parola principală"},
    "enter_master_password": {"en": "Enter your master password", "ro": "Introdu parola ta principală"},
    "please_enter_password": {"en": "Please enter your password", "ro": "Te rugăm să introduci parola"},
    "incorrect_password": {"en": "Incorrect password", "ro": "Parolă incorectă"},
    "your_data_is_encrypted": {"en": "Your data is encrypted", "ro": "Datele tale sunt criptate"},
    "unlock": {"en": "Unlock", "ro": "Deblochează"},
    "unlock_trebnic": {"en": "Unlock Trebnic", "ro": "Deblochează Trebnic"},
    "current_password": {"en": "Current password", "ro": "Parola curentă"},
    "new_password": {"en": "New password", "ro": "Parola nouă"},
    "confirm_new_password": {"en": "Confirm new password", "ro": "Confirmă parola nouă"},
    "please_enter_current_password": {
        "en": "Please enter your current password",
        "ro": "Te rugăm să introduci parola curentă",
    },
    "new_passwords_do_not_match": {"en": "New passwords do not match", "ro": "Parolele noi nu se potrivesc"},
    "current_password_incorrect": {"en": "Current password is incorrect", "ro": "Parola curentă este incorectă"},
    "failed": {"en": "Failed", "ro": "Eșuat"},
    "change_master_password": {"en": "Change master password", "ro": "Schimbă parola principală"},
    "password_changed": {"en": "Password changed successfully", "ro": "Parola a fost schimbată cu succes"},

    # Notification settings
    "notification_settings": {"en": "Notification settings", "ro": "Setări notificări"},
    "notifications_enabled": {"en": "Enable notifications", "ro": "Activează notificările"},
    "daily_digest": {"en": "Morning digest", "ro": "Rezumat dimineața"},
    "inactivity_reminder": {"en": "Don't forget this task today.", "ro": "Nu uita de această treabă azi."},
    "daily_digest_desc": {"en": "Tasks due today summary", "ro": "Rezumatul treburilor de azi"},
    "evening_preview": {"en": "Evening preview", "ro": "Previzualizare seară"},
    "evening_preview_desc": {"en": "Tomorrow's tasks preview", "ro": "Previzualizare treburi mâine"},
    "overdue_nudge": {"en": "Overdue nudge", "ro": "Memento restante"},
    "overdue_nudge_desc": {"en": "Reminder for overdue tasks", "ro": "Memento pentru treburi restante"},
    "task_nudges": {"en": "Task nudges", "ro": "Notificări treburi"},
    "task_nudges_desc": {
        "en": "Action buttons for due and overdue tasks",
        "ro": "Butoane de acțiune pentru treburi scadente și restante",
    },
    "task_nudge_due_today_body": {"en": "Due today", "ro": "De făcut azi"},
    "task_nudge_overdue_body": {"en": "Overdue since {date}", "ro": "Restantă din {date}"},
    "task_nudge_count_many": {"en": "{count} tasks to do", "ro": "{count} treburi de făcut"},
    "task_nudges_summary_title": {
        "en": "{count} tasks need attention",
        "ro": "{count} treburi au nevoie de atenție",
    },
    "task_nudges_summary_body": {
        "en": "Open Trebnic to review all due and overdue tasks",
        "ro": "Deschide Trebnic pentru toate treburile scadente și restante",
    },
    "tasks_due_today": {
        "en": "You have {count} tasks due today",
        "ro": "Ai {count} treburi de făcut azi",
    },
    "tasks_due_tomorrow": {
        "en": "{count} tasks due tomorrow",
        "ro": "{count} treburi de făcut mâine",
    },
    "tasks_overdue": {
        "en": "{count} tasks still overdue",
        "ro": "{count} treburi încă restante",
    },
    "daily_digest_pending": {"en": "Checking today's tasks...", "ro": "Se verifică treburile de azi..."},
    "evening_preview_pending": {"en": "Checking tomorrow's tasks...", "ro": "Se verifică treburile de mâine..."},
    "overdue_nudge_pending": {"en": "Checking overdue tasks...", "ro": "Se verifică treburile restante..."},
    "digest_check_app": {
        "en": "Open Trebnic to check your tasks today",
        "ro": "Deschide Trebnic pentru a verifica treburile de azi",
    },
    "send_overdue_digest_now": {"en": "Send overdue digest now", "ro": "Trimite rezumat restanțe acum"},
    "no_overdue_tasks": {"en": "No overdue tasks", "ro": "Nicio treabă restantă"},
    "overdue_digest_sent": {"en": "Overdue digest sent", "ro": "Rezumat restanțe trimis"},
    "test_notification": {"en": "Test notification", "ro": "Notificare test"},
    "test_notification_title": {"en": "Test notification", "ro": "Notificare test"},
    "test_notification_body": {"en": "Notifications are working!", "ro": "Notificările funcționează!"},
    "test_notification_unavailable": {
        "en": "Notifications are not available on this device",
        "ro": "Notificările nu sunt disponibile pe acest dispozitiv",
    },
    "test_notification_sent": {"en": "Notification sent", "ro": "Notificare trimisă"},
    "test_notification_failed": {"en": "Notification delivery failed", "ro": "Trimiterea notificării a eșuat"},
    "notification_permission_denied": {"en": "Notification permission denied", "ro": "Permisiune notificări refuzată"},
    "notification_permission_granted": {"en": "Notifications enabled", "ro": "Notificări activate"},
    "task_reminder": {"en": "Task to do", "ro": "Treabă de făcut"},
    "unlock_to_see_details": {"en": "Unlock Trebnic to see details", "ro": "Deblochează Trebnic pentru detalii"},
    "timer_complete": {"en": "Timer complete", "ro": "Cronometru finalizat"},
    "tracked_time_on_task": {"en": "Tracked {time} on {task}", "ro": "{time} înregistrat pe {task}"},

    # Timer controller
    "stop_current_timer_first": {
        "en": "Stop current timer first",
        "ro": "Oprește cronometrul curent mai întâi",
    },
    "timer_started_for": {
        "en": "Timer started for '{title}'",
        "ro": "Cronometru pornit pentru '{title}'",
    },
    "timer_recovered": {
        "en": "Timer recovered for '{title}' ({time} elapsed)",
        "ro": "Cronometru recuperat pentru '{title}' ({time} scurs)",
    },
    "timer_discarded": {
        "en": "Under 1 minute: time was not counted.",
        "ro": "Sub 1 minut: timpul nu a fost contorizat.",
    },
    "time_added_to_task": {
        "en": "Added {time} to '{title}'",
        "ro": "{time} adăugat la '{title}'",
    },

    # Task action handler
    "next_occurrence_scheduled": {
        "en": "Next occurrence scheduled for {date}",
        "ro": "Următoarea apariție programată pentru {date}",
    },
    "failed_to_delete_task": {
        "en": "Failed to delete task: {error}",
        "ro": "Nu s-a putut șterge treaba: {error}",
    },
    "task_deleted_single": {
        "en": "'{title}' deleted",
        "ro": "'{title}' șters(ă)",
    },
    "failed_to_delete_tasks": {
        "en": "Failed to delete tasks: {error}",
        "ro": "Nu s-au putut șterge treburile: {error}",
    },
    "deleted_one_occurrence": {
        "en": "Deleted 1 '{title}' occurrence",
        "ro": "1 apariție a '{title}' ștearsă",
    },
    "deleted_n_occurrences": {
        "en": "Deleted {count} '{title}' occurrences",
        "ro": "{count} apariții ale '{title}' șterse",
    },
    "failed_to_duplicate_task": {
        "en": "Failed to duplicate task: {error}",
        "ro": "Nu s-a putut duplica treaba: {error}",
    },
    "task_duplicated_as": {
        "en": "Task duplicated as '{title}'",
        "ro": "Treabă duplicată ca '{title}'",
    },
    "failed_to_postpone_task": {
        "en": "Failed to postpone task: {error}",
        "ro": "Nu s-a putut amâna treaba: {error}",
    },
    "task_postponed_to": {
        "en": "'{title}' postponed to {date}",
        "ro": "'{title}' amânat(ă) la {date}",
    },
    "task_postponed_to_upcoming": {
        "en": "'{title}' postponed to {date} (see Upcoming)",
        "ro": "'{title}' amânat(ă) la {date} (vezi Viitoare)",
    },

    # Task tile - menu items and labels
    "encrypted": {"en": "Encrypted", "ro": "Criptat"},
    "unassigned": {"en": "Unassigned", "ro": "Neatribuit"},
    "stop_timer": {"en": "Stop timer", "ro": "Oprește cronometrul"},
    "start_timer": {"en": "Start timer", "ro": "Pornește cronometru"},
    "rename": {"en": "Rename", "ro": "Redenumește"},
    "reschedule": {"en": "Reschedule", "ro": "Reprogramează"},
    "postpone_by_1_day": {"en": "Postpone by 1 day", "ro": "Amână cu 1 zi"},
    "set_recurrence": {"en": "Set recurrence", "ro": "Setează recurența"},
    "duplicate_task": {"en": "Duplicate task", "ro": "Duplică treaba"},
    "stats": {"en": "Stats", "ro": "Statistici"},
    "task_options": {"en": "Task options", "ro": "Opțiuni treabă"},

    # Timer widget
    "click_to_stop_timer": {
        "en": "Click to stop timer",
        "ro": "Click pentru a opri cronometrul",
    },

    # Task dialogs - Rename
    "rename_task": {"en": "Rename task", "ro": "Redenumește treaba"},
    "task_name_exists": {
        "en": "A task with this name already exists",
        "ro": "O treabă cu acest nume există deja",
    },
    "renamed_to": {"en": "Renamed to '{name}'", "ro": "Redenumit în '{name}'"},

    # Task dialogs - Assign project
    "assign_to_project": {"en": "Assign to project", "ro": "Atribuie proiectului"},
    "unassign": {"en": "Unassign", "ro": "Dezatribuie"},
    "task_assigned_to": {
        "en": "Task assigned to {name}",
        "ro": "Treabă atribuită la {name}",
    },

    # Task dialogs - Date picker
    "select_date": {"en": "Select date", "ro": "Selectează data"},
    "recurrent_tasks_use_pattern": {
        "en": "Recurrent tasks use their recurrence pattern.",
        "ro": "Treburile recurente folosesc modelul de recurență.",
    },
    "edit_recurrence_to_change": {
        "en": "Edit recurrence settings to change schedule.",
        "ro": "Editează setările de recurență pentru a schimba programul.",
    },
    "edit_recurrence": {
        "en": "Edit recurrence",
        "ro": "Editează recurența",
    },
    "no_due_date": {"en": "🚫 No due date", "ro": "🚫 Fără dată limită"},
    "tomorrow": {"en": "Tomorrow", "ro": "Mâine"},
    "pick_a_date": {"en": "Pick a date...", "ro": "Alege o dată..."},
    "due_date_cleared": {"en": "Due date cleared", "ro": "Dată limită ștearsă"},
    "task_moved_to_draft": {
        "en": "Task moved to Draft",
        "ro": "Treabă mutată la Dospit",
    },
    "date_set_to": {"en": "Date set to {date}", "ro": "Dată setată la {date}"},
    "date_set_to_see_today": {
        "en": "Date set to {date} (see Today)",
        "ro": "Dată setată la {date} (vezi Astăzi)",
    },
    "date_set_to_see_upcoming": {
        "en": "Date set to {date} (see Next)",
        "ro": "Dată setată la {date} (vezi Viitoare)",
    },

    # Task dialogs - Recurrence
    "on_these_days": {"en": "On these days", "ro": "În aceste zile"},
    "freq_days": {"en": "Days", "ro": "Zile"},
    "freq_weeks": {"en": "Weeks", "ro": "Săptămâni"},
    "freq_months": {"en": "Months", "ro": "Luni"},
    "enable_recurrence": {"en": "Enable recurrence", "ro": "Activează recurența"},
    "never": {"en": "Never", "ro": "Niciodată"},
    "on_date": {"en": "On date", "ro": "La data"},
    "recur_from_completion": {
        "en": "Recur from completion date",
        "ro": "Recurent de la data finalizării",
    },
    "frequency_label": {"en": "Frequency", "ro": "Frecvență"},
    "repeat_every": {"en": "Repeat every", "ro": "Repetă la fiecare"},
    "behavior": {"en": "Behavior", "ro": "Comportament"},
    "from_completion_explanation": {
        "en": "When enabled, the next occurrence is calculated from the "
              "completion date instead of the original due date. "
              "Useful for habits like 'Every 30 days'.",
        "ro": "Când este activat, următoarea apariție este calculată de la "
              "data finalizării în loc de data limită originală. "
              "Util pentru obiceiuri precum 'La fiecare 30 de zile'.",
    },
    "ends": {"en": "Ends", "ro": "Se termină"},
    "recurrence_updated": {"en": "Recurrence updated", "ro": "Recurență actualizată"},
    "recurrence_disabled": {
        "en": "Recurrence disabled",
        "ro": "Recurență dezactivată",
    },
    "recurrence_day_mon": {"en": "Mo", "ro": "Lu"},
    "recurrence_day_tue": {"en": "Tu", "ro": "Ma"},
    "recurrence_day_wed": {"en": "We", "ro": "Mi"},
    "recurrence_day_thu": {"en": "Th", "ro": "Jo"},
    "recurrence_day_fri": {"en": "Fr", "ro": "Vi"},
    "recurrence_day_sat": {"en": "Sa", "ro": "Sâ"},
    "recurrence_day_sun": {"en": "Su", "ro": "Du"},

    # Task dialogs - Stats
    "time_spent": {"en": "Time spent", "ro": "Timp petrecut"},
    "remaining": {"en": "Remaining", "ro": "Rămas"},
    "progress": {"en": "Progress", "ro": "Progres"},
    "pct_complete": {"en": "{pct}% complete", "ro": "{pct}% finalizat"},
    "time_entries_label": {"en": "Time entries", "ro": "Înregistrări de timp"},
    "view_all_time_entries": {
        "en": "View all time entries",
        "ro": "Vezi toate înregistrările de timp",
    },
    "stats_title": {"en": "Stats: {title}", "ro": "Statistici: {title}"},
    "project_colon": {"en": "Project: {name}", "ro": "Proiect: {name}"},
    "one_time_entry": {"en": "1 time entry", "ro": "1 înregistrare de timp"},
    "n_time_entries": {
        "en": "{count} time entries",
        "ro": "{count} înregistrări de timp",
    },

    # Daily notes
    "daily_note_hint": {
        "en": "Write about your day... Markdown supported",
        "ro": "Scrie despre ziua ta... Markdown suportat",
    },
    "daily_note_saved": {"en": "Daily note saved", "ro": "Notița zilnică salvată"},
    "failed_to_save_note": {
        "en": "Failed to save note: {error}",
        "ro": "Nu s-a putut salva notița: {error}",
    },
    "how_was_your_day": {"en": "How was your day?", "ro": "Cum a fost ziua ta?"},
    "daily_note": {"en": "Daily note", "ro": "Notiță zilnică"},
    "no_note_yet": {"en": "No note yet", "ro": "Nicio notiță încă"},
    "recent_notes": {"en": "Recent notes", "ro": "Notițe recente"},
    "no_notes_yet": {"en": "No notes yet", "ro": "Nicio notiță încă"},
    "no_notes_yet_desc": {
        "en": "Your daily notes will appear here",
        "ro": "Notițele tale zilnice vor apărea aici",
    },
    "todays_note": {"en": "Today's note", "ro": "Notița de azi"},
    "tap_to_write": {"en": "Tap to write about your day", "ro": "Atinge pentru a scrie despre ziua ta"},
    "edit_in_notes": {"en": "Edit in notes", "ro": "Editează în notițe"},
    "delete_note_confirm": {
        "en": "Delete note for {date}?",
        "ro": "Ștergi notița pentru {date}?",
    },
    "daily_note_deleted": {"en": "Note deleted", "ro": "Notiță ștearsă"},
    "failed_to_delete_note": {
        "en": "Failed to delete note: {error}",
        "ro": "Nu s-a putut șterge notița: {error}",
    },
    "edit_note": {"en": "Edit note", "ro": "Editează notița"},
    "refine_hint": {"en": "Refine with AI...", "ro": "Rafinează cu AI..."},
    "refining_note": {"en": "Refining...", "ro": "Se rafinează..."},

    # Task dialogs - Delete recurrence
    "task_is_recurring": {
        "en": "'{title}' is a recurring task.",
        "ro": "'{title}' este o treabă recurentă.",
    },
    "delete_this_occurrence": {
        "en": "Delete this occurrence only",
        "ro": "Șterge doar această apariție",
    },
    "delete_occurrence_explanation": {
        "en": "Removes only this instance. Future occurrences will still "
              "be created when you complete tasks.",
        "ro": "Elimină doar această instanță. Aparițiile viitoare vor fi "
              "create în continuare când finalizezi treburi.",
    },
    "delete_all_occurrences": {
        "en": "Delete all occurrences",
        "ro": "Șterge toate aparițiile",
    },
    "delete_all_explanation": {
        "en": "Removes this task and all other pending/completed instances "
              "with the same recurrence.",
        "ro": "Elimină această treabă și toate celelalte instanțe "
              "în așteptare/finalizate cu aceeași recurență.",
    },
    "delete_recurring_task": {
        "en": "Delete recurring task",
        "ro": "Șterge treaba recurentă",
    },

    # Task details dialog (add details before submit)
    "due_date": {"en": "Due date", "ro": "Dată scadentă"},
    "custom_date": {"en": "Custom...", "ro": "Personalizat..."},
    "none_date": {"en": "No date", "ro": "Fără dată"},

    # Task dialogs - Duration completion
    "drag_to_adjust": {"en": "drag to adjust", "ro": "trage pentru a ajusta"},

    # Claude chat
    "claude_chat": {"en": "Claude chat", "ro": "Chat Claude"},
    "ask_claude": {"en": "Ask Claude...", "ro": "Întreabă-l pe Claude..."},
    "claude_api_key": {"en": "Claude API key", "ro": "Cheie API Claude"},
    "api_key_setup_desc": {
        "en": "Enter your Anthropic API key to chat with Claude. Your key is stored securely on-device and never shared.",
        "ro": (
            "Introdu cheia ta API Anthropic pentru a discuta cu Claude. "
            "Cheia ta este stocată în siguranță pe dispozitiv și nu este partajată niciodată."
        ),
    },
    "api_key_saved": {"en": "API key saved", "ro": "Cheie API salvată"},
    "api_key_required": {"en": "API key required", "ro": "Cheie API necesară"},
    "chat_error": {"en": "Chat error", "ro": "Eroare chat"},
    "invalid_api_key": {
        "en": "Invalid API key. Check your key in settings.",
        "ro": "Cheie API invalidă. Verifică cheia în setări.",
    },
    "change_api_key": {"en": "Change API key", "ro": "Schimbă cheia API"},
    "task_created_chat": {"en": "Created", "ro": "Creat"},
    "task_completed_chat": {"en": "Completed", "ro": "Finalizat"},
    "task_completed": {"en": "Completed \"{title}\"", "ro": "Finalizat „{title}”"},
    "task_deleted_chat": {"en": "Deleted", "ro": "Șters"},
    "task_renamed_chat": {"en": "Renamed", "ro": "Redenumit"},
    "task_postponed_chat": {"en": "Postponed", "ro": "Amânat"},
    "recurrence_set_chat": {"en": "Recurrence set", "ro": "Recurență setată"},
    "time_logged_chat": {"en": "Time logged", "ro": "Timp înregistrat"},
    "draft_created_chat": {"en": "Draft created", "ro": "Ciornă creată"},
    "draft_published_chat": {"en": "Draft published", "ro": "Ciornă publicată"},
    "project_created_chat": {"en": "Project created", "ro": "Proiect creat"},
    "send": {"en": "Send", "ro": "Trimite"},
    "voice_input": {"en": "Voice input", "ro": "Dictare"},
    "stt_not_available": {"en": "Speech recognition not available", "ro": "Recunoașterea vocală nu este disponibilă"},
    "stt_error": {"en": "Voice input error", "ro": "Eroare dictare"},
    "stt_listening": {"en": "Listening...", "ro": "Ascult..."},
    "notif_action_open": {"en": "Open", "ro": "Deschide"},
    "notif_action_start": {"en": "Start", "ro": "Începe"},
    "notif_action_view_stats": {"en": "View stats", "ro": "Vezi statistici"},
    "notif_action_done": {"en": "Done", "ro": "Gata"},
    "notif_action_postpone": {"en": "Postpone 1 day", "ro": "Amână 1 zi"},
    "notif_task_done": {"en": "Task completed", "ro": "Treabă finalizată"},
    "notif_task_postponed": {"en": "Task postponed", "ro": "Treabă amânată"},
    "notif_unlock_first": {"en": "Unlock Trebnic first", "ro": "Deblochează Trebnic mai întâi"},
    "timer_running": {"en": "Timer running", "ro": "Cronometru activ"},
    "timer_elapsed_on_task": {"en": "{time} on {task}", "ro": "{time} pe {task}"},
    "and_n_more": {"en": "and {count} more...", "ro": "si inca {count}..."},
    "tasks_list_locked": {"en": "Unlock to see task details", "ro": "Deblocheaza pentru detalii"},
    "note_empty_for_refine": {"en": "Write something in the note first", "ro": "Scrie ceva in notita mai intai"},

    # HTTP error helpers
    "error_timeout": {"en": "Request timed out. Try again later.", "ro": "Cererea a expirat. Incearca din nou mai tarziu."},
    "error_rate_limit": {"en": "Too many requests. Please wait a moment.", "ro": "Prea multe cereri. Asteapta un moment."},
    "error_server": {"en": "Server error. Try again later.", "ro": "Eroare de server. Incearca din nou mai tarziu."},
    "error_forbidden": {"en": "Access denied.", "ro": "Acces interzis."},
    "error_connection": {
        "en": "Could not connect to server. Check your internet connection.",
        "ro": "Nu s-a putut conecta la server. Verifica conexiunea la internet.",
    },
    "error_unknown_http": {"en": "Something went wrong. Try again later.", "ro": "Ceva nu a mers. Incearca din nou mai tarziu."},

    # Calendar note loading
    "notes_load_failed": {"en": "Failed to load notes", "ro": "Nu s-au putut incarca notitele"},

    # Project validation
    "name_required": {"en": "Name required", "ro": "Numele este obligatoriu"},
    "project_already_exists": {"en": "Project already exists", "ro": "Proiectul exista deja"},

    # Factory reset confirmation
    "type_reset_to_confirm": {
        "en": "Type {keyword} to confirm",
        "ro": "Scrie {keyword} pentru a confirma",
    },
    "reset_keyword": {"en": "RESET", "ro": "RESET"},
    "factory_reset_failed": {
        "en": "Factory reset failed: {error}",
        "ro": "Resetarea totala a esuat: {error}",
    },
}


def get_language() -> str:
    """Get the current language code."""
    return _current_language


def set_language(lang: str) -> None:
    """Set the current language. Call this when AppState.language changes."""
    global _current_language
    if lang in LANGUAGES:
        _current_language = lang


def t(key: str) -> str:
    """Get translated string for the given key.

    Falls back to English if translation not found for current language.
    Falls back to the key itself if not found in any language.
    """
    if key not in _TRANSLATIONS:
        return key

    translations = _TRANSLATIONS[key]

    # Try current language first
    if _current_language in translations:
        return translations[_current_language]

    # Fallback to English
    if "en" in translations:
        return translations["en"]

    # Last resort: return key
    return key


def format_count(value: int, singular_key: str, plural_key: str) -> str:
    number = abs(value)
    unit = t(singular_key if number == 1 else plural_key)
    connector = " de " if get_language() == "ro" and number >= 20 and not 1 <= number % 100 <= 19 else " "
    return f"{value}{connector}{unit}"
