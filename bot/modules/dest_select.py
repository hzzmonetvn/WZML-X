from .. import task_dict, task_dict_lock
from ..helper.mirror_leech_utils.download_utils.dest_select import apply_dest_choice
from ..helper.telegram_helper.message_utils import delete_message


async def dest_choice(_, query):
    data = query.data.split()
    if len(data) < 3:
        await query.answer()
        return
    try:
        mid = int(data[1])
    except ValueError:
        await query.answer()
        return
    value = data[2]
    async with task_dict_lock:
        task = task_dict.get(mid)
    listener = getattr(task, "listener", None)
    if listener is None:
        await query.answer("This task is no longer waiting.", show_alert=True)
        return
    if query.from_user.id != listener.user_id:
        await query.answer("This task is not for you!", show_alert=True)
        return
    if not apply_dest_choice(listener, value):
        await query.answer("Selection already sent.", show_alert=True)
        return
    await query.answer("Destination set")
    await delete_message(query.message)
