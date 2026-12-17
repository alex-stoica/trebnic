"""Internationalization module - provides t("key") for translated strings.

All user-facing text must use t("key") to support multiple languages (EN/RO).
Add new translations to _TRANSLATIONS dict with both "en" and "ro" values.
"""
from datetime import date
from typing import Dict

_current_language: str = "en"
 
LANGUAGES: Dict[str, Dict[str, str]] = {
    "en": {"name": "English", "flag": "🇬🇧", "code": "EN"},
    "ro": {"name": "Română", "flag": "🇷🇴", "code": "RO"},
}
 
_TRANSLATIONS: Dict[str, Dict[str, str]] = { 
    "score_level": {"en": "Level {level}", "ro": "Nivelul {level}"},
    "score_next_level": {"en": "{points} XP to level {level}", "ro": "Încă {points} XP până la nivelul {level}"},
    "score_balance": {"en": "Your score", "ro": "Scorul tău"},
    "score_breakdown": {"en": "Completed +{done} p\nTime worked +{effort} p\nFailed −{failed} p", "ro": "Finalizări +{done} p\nTimp lucrat +{effort} p\nEșecuri −{failed} p"},
    "score_rules": {"en": "Earn 1 p per 15 minutes initially estimated and 1 p per hour worked. Each postponement reduces the completion reward by 10%, up to 50%. Failure deducts 90% of base points. Every 50 XP unlocks a level. Failure penalties do not reduce XP.", "ro": "1 p la fiecare 15 min estimate inițial și 1 p pe oră lucrată. Fiecare amânare reduce recompensa de finalizare cu 10%, până la 50%. O treabă eșuată pierde 90% din punctajul de bază. La fiecare 50 XP urci un nivel. Penalizările nu scad XP."},
    "score_mark_failed": {"en": "Mark as failed", "ro": "Marchează ca eșuată"},
    "score_failed": {"en": "Failed", "ro": "Eșuată"},
    "score_reopen": {"en": "Reopen task", "ro": "Redeschide treaba"},
    "score_fail_confirm": {"en": "Deduct {points} points? Points for recorded work are kept. A repeating task schedules its next occurrence. You can reopen this task from history to undo the failure.", "ro": "Scazi {points} puncte? Păstrezi punctele pentru timpul lucrat. Dacă treaba este recurentă, următoarea apariție se programează automat. Poți anula eșecul redeschizând treaba din istoric."},
    "score_failed_saved": {"en": "Marked as failed. Recorded work is kept.", "ro": "Treabă marcată ca eșuată. Timpul lucrat a fost păstrat."},
    "score_task_reward": {"en": "+{points} p on completion · Postponements: {count}\n+1 p per hour logged. Moving a deadline later or clearing it counts as a postponement. Switching to Reading keeps your points.", "ro": "+{points} p la finalizare · Amânări: {count}\n+1 p pe oră lucrată. Mutarea termenului mai târziu sau ștergerea lui contează ca amânare. Trecerea la lectură păstrează punctajul."},
    "completion_duration": {"en": "How long did it take?", "ro": "Cât ți-a luat?"},
    "completion_without_time": {"en": "Without logging time", "ro": "Fără timp înregistrat"},
    "completion_save_failed": {"en": "Saving was interrupted. Try again. Recorded time will only be counted once.", "ro": "Salvarea nu s-a încheiat. Încearcă din nou. Timpul înregistrat nu se dublează."},
    "not_estimated": {"en": "Not estimated", "ro": "Neestimat"},
    "details_title": {"en": "What needs doing?", "ro": "Ce ai de făcut?"},
    "details_estimate": {"en": "Estimate (minutes)", "ro": "Estimare (minute)"},
    "details_estimate_hint": {"en": "Leave empty if you don't know yet.", "ro": "Lasă gol dacă nu știi încă."},
    "details_no_date": {"en": "No due date", "ro": "Fără termen"},
    "details_notes": {"en": "Task notes", "ro": "Notițe despre treabă"},
    "details_notes_hint": {"en": "Ideas, context, next steps…", "ro": "Idei, context, pașii următori…"},
    "details_repeat": {"en": "Repeat this task", "ro": "Repetă această treabă"},
    "details_days": {"en": "Days", "ro": "Zile"},
    "details_weeks": {"en": "Weeks", "ro": "Săptămâni"},
    "details_months": {"en": "Months", "ro": "Luni"},
    "details_from_completion": {"en": "Count from completion", "ro": "Calculează de la finalizare"},
    "details_until": {"en": "Repeat until (optional)", "ro": "Repetă până la (opțional)"},
    "details_until_hint": {"en": "YYYY-MM-DD · leave empty to repeat indefinitely", "ro": "AAAA-LL-ZZ · lasă gol pentru a repeta fără limită"},
    "details_recurrence_hint": {"en": "Without a due date, the first occurrence is calculated when you save.", "ro": "Fără termen, prima apariție se calculează la salvare."},
    "details_worked": {"en": "Worked {time}", "ro": "Lucrat {time}"},
    "details_estimated": {"en": "Estimated {time}", "ro": "Estimat {time}"},
    "details_invalid_title": {"en": "Enter a title of 1–500 characters.", "ro": "Introdu un titlu de cel mult 500 de caractere. Titlul nu poate fi gol."},
    "details_invalid_estimate": {"en": "Enter a positive duration up to 10080 minutes, or leave empty.", "ro": "Introdu o durată pozitivă de cel mult 10080 de minute sau lasă gol."},
    "details_invalid_project": {"en": "Choose an existing project.", "ro": "Alege un proiect existent."},
    "details_invalid_interval": {"en": "Enter a repeat interval from 1 to 1000.", "ro": "Introdu un interval de repetare între 1 și 1000."},
    "details_invalid_until": {"en": "Enter an end date on or after the first occurrence (YYYY-MM-DD).", "ro": "Introdu data primei apariții sau o dată ulterioară (AAAA-LL-ZZ)."},
    "details_save_failed": {"en": "Could not save. Your edits are still here; try again.", "ro": "Salvarea a eșuat. Modificările tale sunt încă în formular. Încearcă din nou."},
    "details_edit_conflict": {"en": "This field changed elsewhere. Reopen the task to see the latest version.", "ro": "Acest câmp s-a schimbat între timp. Redeschide treaba pentru a vedea noua valoare."},
    "details_saved": {"en": "Task updated", "ro": "Treabă actualizată"},
    "clear_project_filter": {"en": "Clear project filter", "ro": "Șterge filtrul de proiect"},
    "timer_save_failed": {
        "en": "Timer could not save. Restart the app to recover saved time.",
        "ro": "Cronometrul nu a putut salva. Repornește aplicația pentru a recupera timpul salvat.",
    },
    "profile": {"en": "Profile", "ro": "Profil"},
    "user": {"en": "User", "ro": "Utilizator"},
    "tap_photo_to_change": {"en": "Tap photo to change", "ro": "Atinge fotografia pentru a o schimba"},
    "account_age": {"en": "Account age", "ro": "Vechimea contului"},
    "since": {"en": "Since", "ro": "Din"},
    "tasks_completed": {"en": "Tasks completed", "ro": "Treburi finalizate"},
    "total": {"en": "total", "ro": "total"},
    "most_active_project": {"en": "Most time tracked on a project", "ro": "Cel mai mult timp înregistrat pe proiect"},
    "none": {"en": "None", "ro": "Niciunul"},
    "preferences": {"en": "Preferences", "ro": "Preferințe"},
    "color_scheme": {"en": "Color theme", "ro": "Temă de culori"},
    "scheme_classic": {"en": "Classic", "ro": "Clasică"},
    "scheme_petrol_gold": {"en": "Petrol and gold", "ro": "Petrol și auriu"},
    "default_estimated_time": {"en": "Default estimated time", "ro": "Timp estimat implicit"},
    "task_reminder_before_due": {"en": "Make some progress. Due {date}.", "ro": "Mai poți face un pas. Termen: {date}."},
    "details_reminder_time": {"en": "Reminder time (optional)", "ro": "Ora reamintirii (opțional)"},
    "details_reminder_hint": {"en": "Select weekdays for weekly reminders, even without a deadline. Undated tasks at the same time share one notification. No days selected: due date only. Clear the time to disable.", "ro": "Alege zilele pentru un memento săptămânal. Treburile fără termen cu memento la aceeași oră apar într-o singură notificare. Dacă nu alegi zile, primești un memento doar la termen. Șterge ora pentru a-l dezactiva."},
    "undated_reminder_title": {"en": "A little time for these? No deadline.", "ro": "Ai puțin timp pentru acestea? Fără grabă."},
    "details_invalid_reminder": {"en": "Enter a time such as 19:00.", "ro": "Introdu o oră precum 19:00."},
    "details_reminder_needs_date": {"en": "Without a deadline, select at least one reminder weekday.", "ro": "Dacă treaba nu are termen, alege cel puțin o zi pentru memento."},
    "notifications": {"en": "Notifications", "ro": "Notificări"},
    "email_weekly_stats": {"en": "Email weekly stats", "ro": "Statistici săptămânale prin e-mail"},
    "save_preferences": {"en": "Save preferences", "ro": "Salvează preferințele"},
    "preferences_saved": {"en": "Preferences saved", "ro": "Preferințe salvate"},
    "factory_reset": {"en": "Factory reset", "ro": "Resetare totală"},
    "factory_reset_title": {"en": "⚠️ Factory Reset", "ro": "⚠️ Resetare totală"},
    "cannot_be_undone": {"en": "This action cannot be undone!", "ro": "Această acțiune nu poate fi anulată!"},
    "all_data_deleted": {
        "en": "Permanently erase local data and migration copies and disconnect ChatGPT.",
        "ro": "Ștergi definitiv datele locale și copiile de migrare și deconectezi ChatGPT.",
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
    "edit_project": {"en": "Edit project", "ro": "Editează proiectul"},
    "select_icon": {"en": "Select icon", "ro": "Alege o pictogramă"},
    "select_color": {"en": "Select color", "ro": "Alege o culoare"},
    "delete_named_project": {"en": "Delete “{name}”?", "ro": "Ștergi „{name}”?"},
    "icon_label": {"en": "Icon:", "ro": "Pictogramă:"},
    "app_version": {"en": "Trebnic {version} (build {build})", "ro": "Trebnic {version} (build {build})"},
    "color_label": {"en": "Color:", "ro": "Culoare:"},
    "project_name": {"en": "Name", "ro": "Nume"},
    "project_updated": {"en": "Project '{name}' updated", "ro": "Proiectul „{name}” a fost actualizat"},
    "project_created": {"en": "Project '{name}' created", "ro": "Proiectul „{name}” a fost creat"},
    "project_deleted": {
        "en": "Deleted project “{name}”. Tasks removed: {count}.",
        "ro": "Proiectul „{name}” a fost șters. Treburi eliminate: {count}.",
    },
    "project_attached_tasks": {"en": "Tasks ({count})", "ro": "Treburi ({count})"},
    "project_no_tasks": {"en": "No tasks.", "ro": "Nicio treabă."},
    "project_tasks_load_failed": {"en": "Could not load the project’s tasks. Please try again.", "ro": "Lista de treburi nu s-a încărcat. Încearcă din nou."},

    "project_keep_tasks": {"en": "Keep tasks", "ro": "Păstrează treburile"},
    "project_delete_tasks": {"en": "Delete tasks and tracked time", "ro": "Șterge treburile și timpul lor"},
    "project_tasks_kept": {"en": "Deleted “{name}”. Tasks kept: {count}.", "ro": "Proiectul „{name}” a fost șters. Treburi păstrate: {count}."},
    "project_delete_failed": {"en": "Could not delete the project. Please try again.", "ro": "Ștergerea proiectului a eșuat. Încearcă din nou."},

    # Navigation
    "inbox": {"en": "Draft", "ro": "La dospit"},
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
    "success_rate": {"en": "Success rate", "ro": "Rată de succes"},
    "closed_counts": {"en": "{done} completed · {failed} failed", "ro": "{done} rezolvate · {failed} eșuate"},
    "underestimated": {"en": "Underestimated", "ro": "Subestimate"},
    "overestimated": {"en": "Overestimated", "ro": "Supraestimate"},
    "estimate_gap": {"en": "{count} · {sign}{time} ({sign}{percent}%) on average",
                     "ro": "{count} · {sign}{time} ({sign}{percent}%) în medie"},
    "estimate_sample": {"en": "{exact} exact out of {total} completions with an initial estimate and logged time.",
                        "ro": "Estimări exacte · {exact}/{total} dintre treburile rezolvate cu estimare inițială și timp înregistrat."},
    "average_delay": {"en": "Average delay per completed task", "ro": "Întârziere medie pe treabă rezolvată"},
    "delay_value": {"en": "{days} days · {count} with dates", "ro": "{days} zile · {count} cu date cunoscute"},
    "delay_basis": {"en": "Calendar days past the final due date. Early and on-time completions count as zero.",
                    "ro": "Zile calendaristice peste ultima scadență. Treburile rezolvate devreme sau la timp au zero zile întârziere."},
    "largest_completed": {"en": "Largest completed tasks", "ro": "Cele mai mari treburi rezolvate"},
    "largest_failed": {"en": "Largest failed tasks", "ro": "Cele mai mari treburi eșuate"},
    "largest_estimate": {"en": "Largest initial estimate", "ro": "Cea mai mare estimare inițială"},
    "most_work_logged": {"en": "Most time logged", "ro": "Cel mai mult timp lucrat"},
    "taking_longer": {"en": "Taking longer than estimated", "ro": "Durează mai mult decât ai estimat"},
    "faster_than_estimated": {"en": "Faster than estimated", "ro": "Mai repede decât ai estimat"},
    "on_target": {"en": "On target", "ro": "Conform estimării"},
    "no_data_yet": {"en": "No data yet", "ro": "Încă nu există date"},
    "longest_streak": {"en": "Longest streak", "ro": "Cea mai lungă serie"},
    "best_consecutive_run": {"en": "Best consecutive run", "ro": "Cea mai bună serie consecutivă"},
    "days": {"en": "days", "ro": "zile"},
    "day": {"en": "day", "ro": "zi"},
    "weekly_time": {"en": "Weekly time", "ro": "Timp săptămânal"},
    "tracked": {"en": "Tracked", "ro": "Înregistrat"},
    "est_done": {"en": "Est. completed", "ro": "Estimare · finalizate"},
    "est_pending": {"en": "Est. pending", "ro": "Estimare · în așteptare"},
    "estimated": {"en": "Estimated", "ro": "Estimat"},
    "previous_week": {"en": "Previous week", "ro": "Săptămâna anterioară"},
    "previous_four_days": {"en": "Previous 4 days", "ro": "Cele 4 zile anterioare"},
    "next_four_days": {"en": "Next 4 days", "ro": "Următoarele 4 zile"},
    "next_week": {"en": "Next week", "ro": "Săptămâna următoare"},
    "by_project": {"en": "By project", "ro": "Pe proiecte"},
    "tasks": {"en": "tasks", "ro": "treburi"},
    "task_unit": {"en": "task", "ro": "treabă"},
    "complete": {"en": "complete", "ro": "finalizat"},
    "complete_action": {"en": "Complete", "ro": "Finalizare"},
    "reading_mode": {"en": "Reading", "ro": "Lectură"},
    "reading_suggestions": {"en": "Occasional reading suggestions", "ro": "Sugestii ocazionale de lectură"},
    "reading_invitation": {"en": "Got 10 minutes for {book}?", "ro": "Ai 10 minute pentru „{book}”?"},
    "reading_start": {"en": "Start reading", "ro": "Începe lectura"},
    "reading_later": {"en": "In two weeks", "ro": "Peste două săptămâni"},
    "reading_stop": {"en": "Turn off suggestions", "ro": "Oprește sugestiile"},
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
    "backup_password": {"en": "Backup password", "ro": "Parola copiei de siguranță"},
    "backup_restore_protection": {
        "en": "Restored data uses this device’s encryption settings. If encryption is off, the restored data will be stored unencrypted.",
        "ro": "Datele restaurate folosesc setările acestui dispozitiv. Dacă criptarea este dezactivată, datele vor fi stocate în clar.",
    },
    "import_confirm_body": {
        "en": "This will replace all existing data. Are you sure?",
        "ro": "Importul va înlocui toate datele existente. Continui?",
    },
    "data_management": {"en": "Data management", "ro": "Gestionarea datelor"},
    "tooltip_tracked": {"en": "Tracked", "ro": "Înregistrat"},
    "tooltip_est_pending": {"en": "Estimated time for pending tasks", "ro": "Timp estimat pentru treburile în așteptare"},
    "tooltip_est_done": {"en": "Estimated time for completed tasks", "ro": "Timp estimat pentru treburile finalizate"},

    # Help page
    "how_to_use": {"en": "How to use Trebnic", "ro": "Cum să folosești Trebnic"},
    "privacy_first_title": {"en": "Privacy in Trebnic", "ro": "Confidențialitatea în Trebnic"},
    "privacy_first_desc": {
        "en": (
            "Tasks, notes and projects are stored on your device. You can use Trebnic offline without an account. Optional online integrations send the data they need to the service you choose."
        ),
        "ro": (
            "Treburile, notițele și proiectele sunt stocate pe dispozitiv. Poți folosi Trebnic offline, fără cont. Dacă folosești o integrare online, datele necesare sunt trimise serviciului ales."
        ),
    },
    "works_offline": {"en": "Works offline", "ro": "Funcționează offline"},
    "optional_encryption": {"en": "Optional encryption", "ro": "Criptare opțională"},
    "no_tracking": {"en": "No tracking", "ro": "Fără urmărire"},
    "tasks_section": {"en": "Tasks", "ro": "Treburi"},
    "tasks_help_1": {
        "en": "Enter a task name and tap the add button. Check a task to complete it. Tap ▶ to start its timer.",
        "ro": "Scrie numele unei treburi și apasă butonul de adăugare. Bifează treaba pentru a o finaliza. Butonul ▶ îi pornește cronometrul.",
    },
    "tasks_help_2": {
        "en": (
            "The task menu (⋯) lets you rename a task, change its due date or recurrence, review tracked time, or delete it."
        ),
        "ro": (
            "Din meniul ⋯ al unei treburi poți să o redenumești, să îi schimbi termenul sau recurența, să vezi timpul lucrat ori să o ștergi."
        ),
    },
    "projects_section": {"en": "Projects", "ro": "Proiecte"},
    "projects_help_1": {
        "en": "Create projects in the sidebar and choose an icon and a color for each. Select a project to see its tasks.",
        "ro": (
            "Creează proiecte din meniul lateral și alege pentru fiecare o pictogramă și o culoare. Apasă un proiect pentru a-i vedea treburile."
        ),
    },
    "projects_help_2": {
        "en": "The project filter applies to the current view. In Today, for example, it shows only today’s tasks in that project.",
        "ro": "Proiectul selectat filtrează lista curentă. În „Astăzi”, de exemplu, vezi doar treburile de azi din acel proiect.",
    },
    "time_tracking_section": {"en": "Time tracking", "ro": "Înregistrarea timpului"},
    "time_tracking_help_1": {
        "en": "Tap ▶ next to a task to start its timer.",
        "ro": "Apasă ▶ lângă o treabă pentru a porni cronometrul.",
    },
    "time_tracking_help_2": {
        "en": "The timer shows the active task and elapsed time. Stop it to save the session. Only one timer can run at a time.",
        "ro": "Cronometrul afișează treaba activă și timpul scurs. Oprește-l pentru a salva sesiunea. Un singur cronometru poate rula la un moment dat.",
    },
    "time_tracking_help_3": {
        "en": "Open the task’s statistics to review time entries. Entries are stored on your device.",
        "ro": "Deschide statisticile din meniul de opțiuni pentru a vedea istoricul timpului lucrat. Înregistrările se păstrează pe dispozitiv.",
    },
    "recurring_section": {"en": "Recurring tasks", "ro": "Treburi recurente"},
    "recurring_help_1": {
        "en": "Open Task details and turn on Repeat this task.",
        "ro": "Deschide „Detalii despre treabă” și activează „Repetă această treabă”.",
    },
    "recurring_help_2": {
        "en": "Choose the interval in days, weeks, or months. Weekly schedules can also specify days of the week.",
        "ro": (
            "Alege intervalul în zile, săptămâni sau luni. Pentru repetarea săptămânală poți alege și zilele săptămânii."
        ),
    },
    "recurring_help_3": {
        "en": "Completing a recurring task schedules the next occurrence according to its recurrence rule.",
        "ro": "Când finalizezi o treabă recurentă, Trebnic programează următoarea apariție conform regulii alese.",
    },
    "calendar_section": {"en": "Calendar view", "ro": "Vizualizare calendar"},
    "calendar_help_1": {
        "en": "The calendar shows each task on its due date. Use the arrows to change weeks.",
        "ro": (
            "Calendarul afișează treburile în ziua termenului. Folosește săgețile pentru a schimba săptămâna."
        ),
    },
    "security_section": {"en": "Security and encryption", "ro": "Securitate și criptare"},
    "security_help_1": {
        "en": "Enable encryption and choose a master password. Trebnic encrypts task titles, daily notes, and project names with AES-256-GCM.",
        "ro": (
            "Activează criptarea și alege o parolă principală. Trebnic criptează titlurile treburilor, notițele zilnice și numele proiectelor cu AES-256-GCM."
        ),
    },
    "security_help_2": {
        "en": "Your master password stays on your device. Trebnic stores only a verification hash.",
        "ro": (
            "Parola principală rămâne pe dispozitiv. Trebnic păstrează doar o amprentă criptografică pentru verificare."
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
    "feedback_and_support": {"en": "Feedback and support", "ro": "Feedback și sprijin"},
    "support_trebnic": {"en": "Support Trebnic", "ro": "Susține Trebnic"},
    "support_desc_1": {
        "en": "Trebnic is free and works offline. We don’t track your activity or sell your data.",
        "ro": "Trebnic este gratuit și funcționează offline. Nu îți urmărim activitatea și nu îți vindem datele.",
    },
    "support_desc_2": {
        "en": "Donations support development and maintenance. If you find Trebnic useful, you can contribute.",
        "ro": "Donațiile ajută la dezvoltarea și întreținerea aplicației. Dacă Trebnic îți este de folos, poți contribui.",
    },
    "make_donation": {"en": "Make a donation", "ro": "Fă o donație"},
    "category": {"en": "Category", "ro": "Categorie"},
    "issue": {"en": "Issue", "ro": "Problemă"},
    "feature_request": {"en": "Feature request", "ro": "Propunere de funcție"},
    "other": {"en": "Other", "ro": "Altele"},
    "message": {"en": "Message", "ro": "Mesaj"},
    "message_hint": {
        "en": "Describe the issue or feature request...",
        "ro": "Descrie problema sau funcția pe care o propui…",
    },
    "send_feedback": {"en": "Send feedback", "ro": "Trimite feedback"},
    "found_bug": {"en": "Found a bug? Have an idea? Let us know!", "ro": "Ai găsit o problemă sau ai o idee? Scrie-ne!"},
    "feedback_sent": {"en": "Feedback sent, thank you!", "ro": "Mesaj trimis. Mulțumim!"},
    "feedback_failed": {"en": "Failed", "ro": "Trimiterea a eșuat"},
    "error_generic": {"en": "Error: {error}", "ro": "Eroare: {error}"},
    "network_error": {"en": "Network error", "ro": "Eroare de rețea"},
    "please_enter_message": {"en": "Please enter a message", "ro": "Introdu un mesaj"},
    "sending_feedback": {"en": "Sending feedback...", "ro": "Se trimite mesajul…"},
    "feedback_not_configured": {
        "en": "Feedback not configured. Set up your API key below.",
        "ro": "Pentru a trimite feedback, configurează mai jos cheia API.",
    },
    "email_config": {"en": "Email configuration", "ro": "Configurare e-mail"},
    "email_config_desc": {
        "en": "Configure your Resend API key to enable feedback",
        "ro": "Configurează cheia API Resend pentru trimiterea mesajelor de feedback.",
    },
    "resend_api_key": {"en": "Resend API key", "ro": "Cheie API Resend"},
    "feedback_email_label": {"en": "Feedback email", "ro": "Adresă de e-mail pentru feedback"},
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
    "inbox_empty": {"en": "No drafts", "ro": "Nicio treabă la dospit"},
    "inbox_empty_hint": {"en": "Tasks without a due date land here", "ro": "Aici apar treburile fără termen."},
    "project_empty": {"en": "No tasks in this project", "ro": "Nicio treabă în acest proiect"},
    "project_empty_hint": {"en": "Add a task and assign it here", "ro": "Adaugă o treabă în acest proiect."},
    "add_details": {"en": "Add details", "ro": "Detalii"},
    "add_details_tooltip": {
        "en": "Choose the due date, project, and estimated time",
        "ro": "Alege termenul, proiectul și durata estimată",
    },
    "add_new_task": {"en": "Add a new task...", "ro": "Adaugă o treabă…"},
    "estimated_time": {"en": "Estimated time", "ro": "Timp estimat"},
    "time_range_hint": {"en": "5 min – 8 h 20 min", "ro": "5 min - 8 ore 20 min"},
    "task_details": {"en": "Task details", "ro": "Detalii despre treabă"},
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
    "end_after_start": {"en": "End must be after start", "ro": "Ora de sfârșit trebuie să fie după ora de început."},
    "no_future_time": {"en": "Cannot log future time", "ro": "Poți înregistra doar timp deja lucrat."},
    "stop_timer_to_edit": {
        "en": "Stop the timer before editing this entry",
        "ro": "Oprește cronometrul înainte de a edita această înregistrare",
    },
    "log_time": {"en": "Log time", "ro": "Înregistrează timp"},
    "log_time_for": {"en": "Log time for a task", "ro": "Înregistrează timp pentru o treabă"},
    "select_task": {"en": "Select a task", "ro": "Alege o treabă"},
    "completion_date": {"en": "Completion date", "ro": "Data finalizării"},
    "creation_date": {"en": "Creation date", "ro": "Data creării"},
    "date_not_recorded": {"en": "Not recorded", "ro": "Neînregistrată"},
    "set_completion_date": {"en": "Set completion date", "ro": "Setează data finalizării"},
    "no_completion_date": {"en": "No completion date recorded", "ro": "Nicio dată de finalizare înregistrată"},
    "missing_completion_date": {"en": "Missing completion date", "ro": "Fără dată de finalizare"},
    "no_tasks": {"en": "No tasks yet", "ro": "Încă nicio treabă"},
    "set_estimate": {"en": "Set estimate", "ro": "Setează estimarea"},
    "quick_due": {"en": "Due", "ro": "Termen"},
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
    "click_to_edit": {"en": "Click to edit", "ro": "Apasă pentru a edita"},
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
    "click_duration_hint": {"en": "Click duration to edit", "ro": "Apasă durata pentru a o edita"},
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
        "ro": "Folosește amprenta sau recunoașterea facială.",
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
        "en": "Your password stays private. Encryption removes internal migration copies.",
        "ro": "Criptarea șterge copiile interne de migrare. Parola nu se salvează.",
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
    "please_enter_password": {"en": "Please enter your password", "ro": "Introdu parola"},
    "incorrect_password": {"en": "Incorrect password", "ro": "Parolă incorectă"},
    "your_data_is_encrypted": {"en": "Your data is encrypted", "ro": "Datele tale sunt criptate"},
    "unlock": {"en": "Unlock", "ro": "Deblochează"},
    "unlock_trebnic": {"en": "Unlock Trebnic", "ro": "Deblochează Trebnic"},
    "biometric_prompt_reason": {"en": "Confirm your identity to unlock the app.", "ro": "Confirmă-ți identitatea pentru a debloca aplicația."},
    "current_password": {"en": "Current password", "ro": "Parola curentă"},
    "new_password": {"en": "New password", "ro": "Parola nouă"},
    "confirm_new_password": {"en": "Confirm new password", "ro": "Confirmă parola nouă"},
    "please_enter_current_password": {
        "en": "Please enter your current password",
        "ro": "Introdu parola curentă",
    },
    "new_passwords_do_not_match": {"en": "New passwords do not match", "ro": "Parolele noi nu se potrivesc"},
    "current_password_incorrect": {"en": "Current password is incorrect", "ro": "Parola curentă este incorectă"},
    "failed": {"en": "Failed", "ro": "Operația a eșuat"},
    "change_master_password": {"en": "Change master password", "ro": "Schimbă parola principală"},
    "password_changed": {"en": "Password changed successfully", "ro": "Parola a fost schimbată cu succes"},

    # Notification settings
    "notification_settings": {"en": "Notification settings", "ro": "Setări pentru notificări"},
    "notifications_enabled": {"en": "Enable notifications", "ro": "Activează notificările"},
    "quiet_hours_enabled": {"en": "Sleep hours", "ro": "Ore de somn"},
    "quiet_hours_start": {"en": "Bedtime", "ro": "Ora de culcare"},
    "quiet_hours_end": {"en": "Wake-up time", "ro": "Ora de trezire"},
    "daily_digest": {"en": "Morning digest", "ro": "Rezumat de dimineață"},
    "inactivity_reminder": {"en": "Don't forget this task today.", "ro": "Nu uita de această treabă azi."},
    "daily_digest_desc": {"en": "Tasks due today summary", "ro": "Rezumatul treburilor de azi"},
    "evening_preview": {"en": "Evening preview", "ro": "Rezumat de seară"},
    "evening_preview_desc": {"en": "Tomorrow's tasks preview", "ro": "Treburile planificate pentru mâine"},
    "overdue_nudge": {"en": "Overdue nudge", "ro": "Memento pentru restanțe"},
    "overdue_nudge_desc": {"en": "Reminder for overdue tasks", "ro": "Te anunță când ai treburi restante."},
    "task_nudges": {"en": "Task nudges", "ro": "Notificări pentru treburi"},
    "task_nudges_desc": {
        "en": "Action buttons for due and overdue tasks",
        "ro": "Poți finaliza, amâna sau începe treburile direct din notificare.",
    },
    "task_nudge_due_today_body": {"en": "Due today", "ro": "De făcut azi"},
    "task_nudge_overdue_body": {"en": "Overdue since {date}", "ro": "Restantă din {date}"},
    "task_nudge_count_many": {"en": "Tasks to do: {count}", "ro": "Treburi de făcut: {count}"},
    "task_nudges_summary_title": {
        "en": "Tasks to review: {count}",
        "ro": "Treburi de verificat: {count}",
    },
    "task_nudges_summary_body": {
        "en": "Open Trebnic to review all due and overdue tasks",
        "ro": "Deschide Trebnic pentru toate treburile scadente și restante",
    },
    "tasks_due_today": {
        "en": "Tasks due today: {count}",
        "ro": "Treburi cu termen astăzi: {count}",
    },
    "tasks_due_tomorrow": {
        "en": "Tasks due tomorrow: {count}",
        "ro": "Treburi cu termen mâine: {count}",
    },
    "tasks_overdue": {
        "en": "Overdue tasks: {count}",
        "ro": "Treburi restante: {count}",
    },
    "daily_digest_pending": {"en": "Checking today's tasks...", "ro": "Se verifică treburile de azi…"},
    "evening_preview_pending": {"en": "Checking tomorrow's tasks...", "ro": "Se verifică treburile de mâine…"},
    "overdue_nudge_pending": {"en": "Checking overdue tasks...", "ro": "Se verifică treburile restante…"},
    "no_tasks_today_reminder": {
        "en": "No tasks planned for today. Want to add one?",
        "ro": "Nu ai treburi planificate pentru azi. Vrei să adaugi una?",
    },
    "send_overdue_digest_now": {"en": "Send overdue digest now", "ro": "Trimite acum rezumatul restanțelor"},
    "no_overdue_tasks": {"en": "No overdue tasks", "ro": "Nicio treabă restantă"},
    "overdue_digest_sent": {"en": "Overdue digest sent", "ro": "Rezumatul restanțelor a fost trimis"},
    "test_notification": {"en": "Test notification", "ro": "Testează notificările"},
    "test_notification_title": {"en": "Test notification", "ro": "Notificare de test"},
    "test_notification_body": {"en": "Notifications are working!", "ro": "Notificările funcționează!"},
    "test_notification_unavailable": {
        "en": "Notifications are not available on this device",
        "ro": "Notificările nu sunt disponibile pe acest dispozitiv",
    },
    "test_notification_sent": {"en": "Notification sent", "ro": "Notificare trimisă"},
    "notification_retry": {"en": "Settings saved. Retrying notification update.", "ro": "Setări salvate. Reîncerc actualizarea notificărilor."},
    "test_notification_failed": {"en": "Notification delivery failed", "ro": "Trimiterea notificării a eșuat"},
    "notification_permission_denied": {"en": "Notification permission denied", "ro": "Accesul la notificări a fost refuzat."},
    "alarm_exact": {"en": "Personal reminders use exact alarms.", "ro": "Reminderele personale folosesc alarme exacte."},
    "alarm_approximate": {"en": "Android may delay personal reminders.", "ro": "Android poate întârzia reminderele personale."},
    "alarm_access": {"en": "Allow exact alarms", "ro": "Permite alarme exacte"},
    "alarm_unknown": {"en": "Could not check alarm access.", "ro": "Nu am putut verifica accesul la alarme."},
    "alarm_saved": {"en": "Saved. Android may delay this reminder.", "ro": "Salvat. Android poate întârzia acest reminder."},
    "alarm_disabled": {"en": "Saved. Enable notifications in Profile to get reminders.", "ro": "Salvat. Activează notificările în Profil pentru a primi remindere."},
    "notification_permission_granted": {"en": "Notifications enabled", "ro": "Notificări activate"},
    "task_reminder": {"en": "Task to do", "ro": "Treabă de făcut"},
    "unlock_to_see_details": {"en": "Unlock Trebnic to see details", "ro": "Deblochează Trebnic pentru detalii"},
    "timer_complete": {"en": "Timer complete", "ro": "Cronometru finalizat"},
    "tracked_time_on_task": {"en": "Tracked {time} on {task}", "ro": "Timp înregistrat pentru „{task}”: {time}"},

    # Timer controller
    "stop_current_timer_first": {
        "en": "Stop current timer first",
        "ro": "Oprește cronometrul curent mai întâi",
    },
    "timer_started_for": {
        "en": "Timer started for '{title}'",
        "ro": "Cronometru pornit pentru „{title}”",
    },
    "timer_recovered": {
        "en": "Timer recovered for '{title}' ({time} elapsed)",
        "ro": "Cronometru reluat pentru „{title}”. Timp scurs: {time}.",
    },
    "timer_discarded": {
        "en": "Under 1 minute: time was not counted.",
        "ro": "Sub 1 minut: timpul nu a fost contorizat.",
    },
    "time_added_to_task": {
        "en": "Added {time} to '{title}'",
        "ro": "Timp adăugat la „{title}”: {time}",
    },

    # Task action handler
    "next_occurrence_scheduled": {
        "en": "Next occurrence scheduled for {date}",
        "ro": "Următoarea apariție este programată pentru {date}",
    },
    "failed_to_delete_task": {
        "en": "Failed to delete task: {error}",
        "ro": "Nu s-a putut șterge treaba: {error}",
    },
    "task_deleted_single": {
        "en": "'{title}' deleted",
        "ro": "Ai șters treaba „{title}”.",
    },
    "failed_to_delete_tasks": {
        "en": "Failed to delete tasks: {error}",
        "ro": "Nu s-au putut șterge treburile: {error}",
    },
    "deleted_one_occurrence": {
        "en": "Deleted 1 '{title}' occurrence",
        "ro": "Ai șters o apariție din seria „{title}”.",
    },
    "deleted_n_occurrences": {
        "en": "Deleted {count} '{title}' occurrences",
        "ro": "Apariții șterse din seria „{title}”: {count}.",
    },
    "failed_to_duplicate_task": {
        "en": "Failed to duplicate task: {error}",
        "ro": "Nu s-a putut duplica treaba: {error}",
    },
    "task_duplicated_as": {
        "en": "Task duplicated as '{title}'",
        "ro": "Ai creat copia „{title}”.",
    },
    "failed_to_postpone_task": {
        "en": "Failed to postpone task: {error}",
        "ro": "Nu s-a putut amâna treaba: {error}",
    },
    "task_postponed_to": {
        "en": "'{title}' postponed to {date}",
        "ro": "Ai amânat „{title}” pentru {date}.",
    },
    "task_postponed_to_upcoming": {
        "en": "'{title}' postponed to {date} (see Upcoming)",
        "ro": "Ai amânat „{title}” pentru {date}. O găsești în „Viitoare”.",
    },

    # Task tile - menu items and labels
    "encrypted": {"en": "Encrypted", "ro": "Criptat"},
    "unassigned": {"en": "Unassigned", "ro": "Fără proiect"},
    "stop_timer": {"en": "Stop timer", "ro": "Oprește cronometrul"},
    "start_timer": {"en": "Start timer", "ro": "Pornește cronometrul"},
    "rename": {"en": "Rename", "ro": "Redenumește"},
    "reschedule": {"en": "Reschedule", "ro": "Reprogramează"},
    "postpone_by_1_day": {"en": "Postpone by 1 day", "ro": "Amână cu 1 zi"},
    "reading_without_deadline": {"en": "This reading task has no deadline to postpone.", "ro": "Această lectură nu are un termen de amânat."},
    "set_recurrence": {"en": "Set recurrence", "ro": "Setează recurența"},
    "duplicate_task": {"en": "Duplicate task", "ro": "Duplică treaba"},
    "stats": {"en": "Stats", "ro": "Statistici"},
    "task_options": {"en": "Task options", "ro": "Opțiuni pentru treabă"},

    # Timer widget
    "click_to_stop_timer": {
        "en": "Click to stop timer",
        "ro": "Apasă pentru a opri cronometrul",
    },

    # Task dialogs - Rename
    "rename_task": {"en": "Rename task", "ro": "Redenumește treaba"},
    "task_name_exists": {
        "en": "A task with this name already exists",
        "ro": "O treabă cu acest nume există deja",
    },
    "renamed_to": {"en": "Renamed to '{name}'", "ro": "Noul nume este „{name}”."},

    # Task dialogs - Assign project
    "assign_to_project": {"en": "Assign to project", "ro": "Atribuie unui proiect"},
    "choose_project": {"en": "Choose project", "ro": "Alege proiectul"},
    "project_suggestion": {"en": "{name} · suggested", "ro": "{name} · sugerat"},
    "unassign": {"en": "Unassign", "ro": "Elimină din proiect"},
    "task_assigned_to": {
        "en": "Task assigned to {name}",
        "ro": "Treaba a fost atribuită proiectului „{name}”.",
    },

    # Task dialogs - Date picker
    "select_date": {"en": "Select date", "ro": "Selectează data"},
    "recurrent_tasks_use_pattern": {
        "en": "Recurrent tasks use their recurrence pattern.",
        "ro": "Treburile recurente urmează regula de repetare.",
    },
    "edit_recurrence_to_change": {
        "en": "Edit recurrence settings to change schedule.",
        "ro": "Editează recurența pentru a schimba programul.",
    },
    "edit_recurrence": {
        "en": "Edit recurrence",
        "ro": "Editează recurența",
    },
    "no_due_date": {"en": "🚫 No due date", "ro": "Fără termen"},
    "tomorrow": {"en": "Tomorrow", "ro": "Mâine"},
    "pick_a_date": {"en": "Pick a date...", "ro": "Alege o dată…"},
    "due_date_cleared": {"en": "Due date cleared", "ro": "Termen eliminat"},
    "task_moved_to_draft": {
        "en": "Task moved to Draft",
        "ro": "Treabă mutată în „La dospit”",
    },
    "date_set_to": {"en": "Date set to {date}", "ro": "Termen stabilit pentru {date}"},
    "date_set_to_see_today": {
        "en": "Date set to {date} (see Today)",
        "ro": "Termen stabilit pentru {date}. Vezi „Astăzi”.",
    },
    "date_set_to_see_upcoming": {
        "en": "Date set to {date} (see Next)",
        "ro": "Termen stabilit pentru {date}. Vezi „Viitoare”.",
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
        "ro": "Calculează de la finalizare",
    },
    "frequency_label": {"en": "Frequency", "ro": "Frecvență"},
    "repeat_every": {"en": "Repeat every", "ro": "Repetă la fiecare"},
    "behavior": {"en": "Behavior", "ro": "Comportament"},
    "from_completion_explanation": {
        "en": "When enabled, the next occurrence is calculated from the "
              "completion date instead of the original due date. "
              "Useful for habits like 'Every 30 days'.",
        "ro": "Dacă activezi opțiunea, intervalul până la următoarea apariție începe în ziua finalizării. În caz contrar, începe la termenul inițial.",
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
    "time_spent": {"en": "Spent", "ro": "Petrecut"},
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
        "ro": "Înregistrări de timp: {count}",
    },

    # Daily notes
    "daily_note_hint": {
        "en": "Write about your day... Markdown supported",
        "ro": "Scrie despre ziua ta… Poți folosi Markdown.",
    },
    "task_note_appended": {"en": "Task note added", "ro": "Notiță adăugată la treabă"},
    "daily_note_saved": {"en": "Daily note saved", "ro": "Notița zilei a fost salvată"},
    "failed_to_save_note": {
        "en": "Failed to save note: {error}",
        "ro": "Nu s-a putut salva notița: {error}",
    },
    "how_was_your_day": {"en": "How was your day?", "ro": "Cum a fost ziua ta?"},
    "daily_note": {"en": "Daily note", "ro": "Notiță zilnică"},
    "no_note_yet": {"en": "No note yet", "ro": "Nicio notiță încă"},
    "recent_notes": {"en": "Recent notes", "ro": "Notițe recente"},
    "older_notes": {"en": "Show older notes", "ro": "Arată notițe mai vechi"},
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
        "ro": "„{title}” este o treabă recurentă.",
    },
    "delete_this_occurrence": {
        "en": "Delete this occurrence only",
        "ro": "Șterge doar această apariție",
    },
    "delete_occurrence_explanation": {
        "en": "Delete only the selected occurrence. Other occurrences in the series are kept.",
        "ro": "Șterge numai apariția selectată. Celelalte apariții din serie se păstrează.",
    },
    "delete_all_occurrences": {
        "en": "Delete all occurrences",
        "ro": "Șterge toate aparițiile",
    },
    "delete_all_explanation": {
        "en": "Delete every occurrence in this series, including its history.",
        "ro": "Șterge toate aparițiile din această serie, inclusiv istoricul.",
    },
    "delete_recurring_task": {
        "en": "Delete recurring task",
        "ro": "Șterge treaba recurentă",
    },

    # Task details dialog (add details before submit)
    "due_date": {"en": "Due date", "ro": "Termen"},
    "custom_date": {"en": "Custom...", "ro": "Alege o dată…"},
    "none_date": {"en": "No date", "ro": "Fără termen"},

    # Task dialogs - Duration completion
    "drag_to_adjust": {"en": "drag to adjust", "ro": "Trage pentru a regla durata"},

    "relu_chat": {"en": "Relu Chat", "ro": "Chat Relu"},
    "ask_relu": {"en": "Ask Relu to get something done…", "ro": "Ce să rezolve Relu?"},
    "relu_intro": {"en": "Relu gets things done.", "ro": "Relu rezolvă lucruri."},
    "provider_api_key": {"en": "Anthropic API key", "ro": "Cheie API Anthropic"},
    "remove_project_filter": {"en": "Remove {project} filter", "ro": "Elimină filtrul pentru {project}"},
    "expand_projects": {"en": "Expand projects", "ro": "Extinde lista de proiecte"},
    "collapse_projects": {"en": "Collapse projects", "ro": "Restrânge lista de proiecte"},
    "recurrence_cleared_chat": {"en": "Recurrence cleared", "ro": "Recurență eliminată"},
    "due_updated_chat": {"en": "Due date updated", "ro": "Termen actualizat"},
    "project_updated_chat": {"en": "Project assignment updated", "ro": "Proiect actualizat"},
    "api_key_setup_desc": {
        "en": "Enter your provider’s API key to use chat. The key is stored on your device and authenticates requests to the service.",
        "ro": (
            "Introdu cheia API a furnizorului pentru a folosi chatul. Cheia se păstrează pe dispozitiv și autentifică solicitările către serviciu."
        ),
    },
    "api_key_saved": {"en": "API key saved", "ro": "Cheie API salvată"},
    "api_key_required": {"en": "API key required", "ro": "Cheie API necesară"},
    "chat_error": {"en": "Chat error", "ro": "Eroare în conversație"},
    "invalid_api_key": {
        "en": "Invalid API key. Check your key in settings.",
        "ro": "Cheie API invalidă. Verifică cheia în setări.",
    },
    "change_api_key": {"en": "Change API key", "ro": "Schimbă cheia API"},
    "task_created_chat": {"en": "Created", "ro": "Treabă creată"},
    "task_completed_chat": {"en": "Completed", "ro": "Treabă finalizată"},
    "task_completed": {"en": "Completed \"{title}\"", "ro": "Ai finalizat „{title}”."},
    "task_deleted_chat": {"en": "Deleted", "ro": "Treabă ștearsă"},
    "task_renamed_chat": {"en": "Renamed", "ro": "Treabă redenumită"},
    "task_postponed_chat": {"en": "Postponed", "ro": "Treabă amânată"},
    "recurrence_set_chat": {"en": "Recurrence set", "ro": "Recurență configurată"},
    "time_logged_chat": {"en": "Time logged", "ro": "Timp înregistrat"},
    "draft_created_chat": {"en": "Draft created", "ro": "Ciornă creată"},
    "draft_published_chat": {"en": "Draft published", "ro": "Ciornă publicată"},
    "project_created_chat": {"en": "Project created", "ro": "Proiect creat"},
    "send": {"en": "Send", "ro": "Trimite"},
    "voice_input": {"en": "Voice input", "ro": "Dictare"},
    "stt_not_available": {"en": "Speech recognition not available", "ro": "Recunoașterea vocală nu este disponibilă"},
    "stt_error": {"en": "Voice input error", "ro": "Eroare la dictare"},
    "stt_listening": {"en": "Listening...", "ro": "Se ascultă…"},
    "notification_reminders_channel": {"en": "Task reminders", "ro": "Mementouri pentru treburi"},
    "notification_reminders_desc": {"en": "Reminders for scheduled tasks", "ro": "Mementouri pentru treburile planificate"},
    "notification_organization_channel": {"en": "Project reminders", "ro": "Organizarea proiectelor"},
    "notification_organization_desc": {"en": "Occasional reminders about tasks without a project", "ro": "Mementouri ocazionale pentru treburile fără proiect"},
    "notification_reading_channel": {"en": "Reading suggestions", "ro": "Sugestii de lectură"},
    "notif_action_open": {"en": "Open", "ro": "Deschide"},
    "notif_action_start": {"en": "Start", "ro": "Pornește"},
    "notif_action_view_stats": {"en": "View stats", "ro": "Vezi statisticile"},
    "notif_action_done": {"en": "Done", "ro": "Finalizare"},
    "notif_action_postpone": {"en": "Postpone 1 day", "ro": "Amână o zi"},
    "notif_task_done": {"en": "Task completed", "ro": "Treabă finalizată"},
    "notif_task_postponed": {"en": "Task postponed", "ro": "Treabă amânată"},
    "notif_unlock_first": {"en": "Unlock Trebnic first", "ro": "Deblochează Trebnic mai întâi"},
    "unassigned_review_title": {"en": "Tasks without a project", "ro": "Treburi fără proiect"},
    "unassigned_review_body": {"en": "To organize: {count}. Choose a project when you have a moment.", "ro": "De organizat: {count}. Alege un proiect când ai un moment."},
    "unassigned_empty": {"en": "All pending tasks have a project", "ro": "Toate treburile neterminate au un proiect"},
    "timer_running": {"en": "Timer running", "ro": "Cronometru activ"},
    "timer_elapsed_on_task": {"en": "{time} on {task}", "ro": "{time} pentru „{task}”"},
    "and_n_more": {"en": "and {count} more…", "ro": "și încă {count}…"},
    "tasks_list_locked": {"en": "Unlock to see task details", "ro": "Deblochează Trebnic pentru a vedea detaliile treburilor."},
    "note_empty_for_refine": {"en": "Write something in the note first", "ro": "Scrie mai întâi câteva cuvinte în notiță."},

    # HTTP error helpers
    "error_timeout": {"en": "Request timed out. Try again later.", "ro": "Cererea a expirat. Încearcă din nou mai târziu."},
    "error_rate_limit": {"en": "Too many requests. Please wait a moment.", "ro": "Prea multe cereri. Așteaptă puțin."},
    "error_server": {"en": "Server error. Try again later.", "ro": "Eroare de server. Încearcă din nou mai târziu."},
    "error_forbidden": {"en": "Access denied.", "ro": "Acces interzis."},
    "error_connection": {
        "en": "Could not connect to server. Check your internet connection.",
        "ro": "Conectarea la server a eșuat. Verifică legătura la internet.",
    },
    "error_unknown_http": {"en": "Something went wrong. Try again later.", "ro": "A apărut o eroare. Încearcă din nou mai târziu."},

    # Calendar note loading
    "notes_load_failed": {"en": "Failed to load notes", "ro": "Notițele nu au putut fi încărcate."},

    # Project validation
    "name_required": {"en": "Name required", "ro": "Numele este obligatoriu"},
    "project_already_exists": {"en": "Project already exists", "ro": "Proiectul există deja"},

    # Factory reset confirmation
    "type_reset_to_confirm": {
        "en": "Type {keyword} to confirm",
        "ro": "Scrie {keyword} pentru a confirma",
    },
    "reset_keyword": {"en": "RESET", "ro": "RESET"},
    "factory_reset_failed": {
        "en": "Factory reset failed: {error}",
        "ro": "Resetarea totală a eșuat: {error}",
    },
    "duration_hour": {"en": "{count} hr", "ro": "{count} oră"},
    "duration_hours": {"en": "{count} hrs", "ro": "{count} ore"},
    "load_data_error": {"en": "Could not load data: {error}", "ro": "Datele nu au putut fi încărcate: {error}"},
    "chat_incomplete": {"en": "Could not complete the request.", "ro": "Cererea nu a putut fi finalizată."},
    "backup_export_hint": {"en": "JSON retains encryption. Dates remain readable.", "ro": "JSON păstrează criptarea. Datele calendaristice rămân lizibile."},
    "backup_import_hint": {"en": "Choose a JSON backup to replace the data on this device.", "ro": "Alege o copie JSON pentru a înlocui datele de pe acest dispozitiv."},
    "backup_invalid": {"en": "Choose a Trebnic backup in JSON format.", "ro": "Alege o copie de siguranță Trebnic în format JSON."},
    "feedback_email_subject": {"en": "Trebnic feedback", "ro": "Feedback pentru Trebnic"},
    "feedback_email_heading": {"en": "New feedback", "ro": "Feedback nou"},
    "feedback_email_footer": {"en": "Sent from Trebnic", "ro": "Trimis din Trebnic"},
    "task_with_estimate": {"en": "task with an estimate", "ro": "treabă cu estimare"},
    "profile_no_project_time": {"en": "No time tracked on a project yet", "ro": "Încă nu ai înregistrat timp pe niciun proiect"},
    "profile_tied_time": {"en": "{projects} · {duration} each", "ro": "{projects} · câte {duration}"},
    "bridge_title": {"en": "ChatGPT connection", "ro": "Conexiune ChatGPT"},
    "bridge_address": {"en": "Bridge address", "ro": "Adresa conexiunii"},
    "bridge_token": {"en": "Device access token", "ro": "Tokenul de acces al dispozitivului"},
    "bridge_help": {"en": "Connect once. Trebnic reconnects when reopened until you choose Disconnect.", "ro": "Conectează-te o dată. Trebnic se reconectează la redeschidere până alegi „Deconectează”."},
    "bridge_connect": {"en": "Connect", "ro": "Conectează"},
    "bridge_disconnect": {"en": "Disconnect", "ro": "Deconectează"},
    "bridge_disconnected": {"en": "Disconnected", "ro": "Deconectat"},
    "bridge_connected": {"en": "Connected", "ro": "Conectat"},
    "bridge_retrying": {"en": "Connection interrupted. Retrying…", "ro": "Conexiunea s-a întrerupt. Se reîncearcă…"},
    "bridge_connect_error": {"en": "Could not connect. Check the address, token and notification permission.", "ro": "Conectarea a eșuat. Verifică adresa, tokenul și permisiunea pentru notificări."},
    "bridge_auth_error": {"en": "Device access was rejected. Check the device token.", "ro": "Accesul dispozitivului a fost refuzat. Verifică tokenul dispozitivului."},
    "bridge_http_error": {"en": "The server rejected the request. Check the bridge address.", "ro": "Serverul a respins cererea. Verifică adresa conexiunii."},
    "bridge_dns_error": {"en": "Could not resolve the server name. Check the address and network.", "ro": "Numele serverului nu a fost găsit. Verifică adresa și rețeaua."},
    "bridge_tls_error": {"en": "TLS verification failed. Check the server certificate and the device clock.", "ro": "Verificarea TLS a eșuat. Verifică certificatul serverului și ceasul dispozitivului."},
    "bridge_timeout_error": {"en": "The connection timed out. Check the network and retry.", "ro": "Conexiunea a expirat. Verifică rețeaua și reîncearcă."},
    "bridge_network_error": {"en": "Could not reach the server. Check your network.", "ro": "Serverul nu a putut fi contactat. Verifică rețeaua."},
    "bridge_background_error": {"en": "Android could not start the connection service. Reopen Trebnic and check notification access.", "ro": "Android nu a putut porni serviciul. Redeschide Trebnic și verifică permisiunea pentru notificări."},
    "bridge_storage_error": {"en": "Could not access a local connection file. Check device storage.", "ro": "Un fișier local al conexiunii nu a putut fi accesat. Verifică spațiul disponibil."},
    "bridge_https_required": {"en": "Use the HTTPS address of your private Trebnic bridge.", "ro": "Folosește adresa HTTPS a conexiunii tale private Trebnic."},
    "bridge_token_required": {"en": "Enter the device access token.", "ro": "Introdu tokenul de acces al dispozitivului."},
    "bridge_wrong_service": {"en": "This address is not a Trebnic bridge.", "ro": "La această adresă nu există o conexiune Trebnic."},
    "bridge_permission": {"en": "Allow notifications to keep Trebnic connected.", "ro": "Permite notificările pentru a menține Trebnic conectat."},
    "bridge_notification_title": {"en": "Trebnic · ChatGPT connected", "ro": "Trebnic · ChatGPT conectat"},
    "reminder_private": {"en": "Trebnic reminder", "ro": "Memento Trebnic"},
    "reminder_overflow": {"en": "Check upcoming reminders in Trebnic.", "ro": "Verifică mementourile următoare în Trebnic."},
    "bridge_notification_body": {"en": "Connected until {until}. Stop pauses until reconnect.", "ro": "Conectat până la {until}. Stop suspendă până la reconectare."},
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
}


def get_language() -> str:
    """Get the current language code."""
    return _current_language


_CALENDAR_WORDS = {
    "en": (
        "Monday Tuesday Wednesday Thursday Friday Saturday Sunday",
        "Mon Tue Wed Thu Fri Sat Sun",
        "January February March April May June July August September October November December",
        "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec",
    ),
    "ro": (
        "luni marți miercuri joi vineri sâmbătă duminică",
        "lun. mar. mie. joi vin. sâm. dum.",
        "ianuarie februarie martie aprilie mai iunie iulie august septembrie octombrie noiembrie decembrie",
        "ian. feb. mar. apr. mai iun. iul. aug. sept. oct. nov. dec.",
    ),
}


def format_date(value: date, pattern: str) -> str:
    language = get_language()
    if language == "ro":
        pattern = pattern.replace("%b %d, %Y", "%d %b %Y").replace("%b %d", "%d %b")
    else:
        pattern = pattern.replace("%d.%m.%Y", "%m/%d/%Y").replace("%d.%m", "%m/%d")
    days, short_days, months, short_months = _CALENDAR_WORDS[language]
    for token, words, index in (
        ("%A", days, value.weekday()), ("%a", short_days, value.weekday()),
        ("%B", months, value.month - 1), ("%b", short_months, value.month - 1),
    ):
        pattern = pattern.replace(token, words.split()[index])
    return value.strftime(pattern)


def format_number(value: float, digits: int | None = 1) -> str:
    number = f"{value:g}" if digits is None else f"{value:.{digits}f}"
    return number.replace(".", ",") if get_language() == "ro" else number


def format_points(value: float) -> str:
    return format_number(value, 2).rstrip("0").rstrip(".,")


def format_count(value: int, singular_key: str, plural_key: str) -> str:
    number = abs(value)
    unit = t(singular_key if number == 1 else plural_key)
    connector = " de " if get_language() == "ro" and number >= 20 and not 1 <= number % 100 <= 19 else " "
    return f"{value}{connector}{unit}"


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
