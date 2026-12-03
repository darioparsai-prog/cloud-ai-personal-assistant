"""Rappel santé : question à 11h, relance toutes les heures jusqu'à confirmation.

Le nom du traitement vient du .env (NOM_TRAITEMENT) : il n'apparaît pas dans le code.
"""
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import CallbackQueryHandler, CommandHandler

from config import HEURE_SANTE, NOM_TRAITEMENT, OWNER_ID, RELANCE_SANTE_HEURE_MAX, RELANCE_SANTE_S
from utils import envoyer, esc_md, maintenant

JOB_RELANCE = "relance_sante"


def _arreter_relances(job_queue):
    for job in job_queue.get_jobs_by_name(JOB_RELANCE):
        job.schedule_removal()


async def _poser_la_question(context):
    clavier = InlineKeyboardMarkup([[
        InlineKeyboardButton("Oui ✅", callback_data="sante_oui"),
        InlineKeyboardButton("Non ⏳", callback_data="sante_non"),
    ]])
    await envoyer(
        context.bot, OWNER_ID,
        f"💊 **Rappel santé**\n\nAs-tu pris {esc_md(NOM_TRAITEMENT)} ?",
        reply_markup=clavier,
    )


async def _relance(context):
    if maintenant().hour >= RELANCE_SANTE_HEURE_MAX:   # pas de relance en pleine nuit
        _arreter_relances(context.job_queue)
        return
    await _poser_la_question(context)


async def rappel_initial(context):
    _arreter_relances(context.job_queue)
    await _poser_la_question(context)
    context.job_queue.run_repeating(_relance, interval=RELANCE_SANTE_S, first=RELANCE_SANTE_S, name=JOB_RELANCE)


async def cmd_test_sante(update, context):
    await _poser_la_question(context)


async def bouton_sante(update, context):
    query = update.callback_query
    await query.answer()
    if query.data == "sante_oui":
        _arreter_relances(context.job_queue)
        await query.edit_message_text(f"✅ C'est noté ! {NOM_TRAITEMENT} pris. Prochain rappel demain à 11 h.")
    elif query.data == "sante_non":
        await query.edit_message_text("⏳ Entendu. Je te redemanderai dans 1 heure.")


def register(app):
    app.add_handler(CommandHandler("test_sante", cmd_test_sante))
    app.add_handler(CallbackQueryHandler(bouton_sante, pattern=r"^sante_"))
    app.job_queue.run_daily(rappel_initial, time=HEURE_SANTE)
    return []
