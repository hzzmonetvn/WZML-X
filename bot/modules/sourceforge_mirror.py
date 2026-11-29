from .. import task_dict, task_dict_lock
from ..helper.mirror_leech_utils.download_utils.sourceforge_select import apply_choice
from ..helper.telegram_helper.message_utils import delete_message


async def mirror_select(_, query):
    data = query.data.split()
    if len(data) < 3:
        await query.answer()
        return
    mid, choice = data[1], data[2]
    try:
        mid = int(mid)
    except ValueError:
        await query.answer()
        return
    async with task_dict_lock:
        task = task_dict.get(mid)
    listener = getattr(task, "listener", None)
    if listener is None:
        await query.answer("This task is no longer waiting.", show_alert=True)
        return
    if query.from_user.id != listener.user_id:
        await query.answer("This task is not for you!", show_alert=True)
        return
    if not apply_choice(listener, "cancel" if choice == "cancel" else choice):
        await query.answer("Selection already sent.", show_alert=True)
        return
    await query.answer(f"Mirror: {choice}")
    if choice == "cancel":
        listener.is_cancelled = True
    await delete_message(query.message)
