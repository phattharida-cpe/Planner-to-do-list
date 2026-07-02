@app.route('/quick_add', methods=['POST'])
# @login_required
# def quick_add():
#     title = request.form.get('title')
#     if title:
#         # [แก้] สร้างงานด้วยสถานะ 'General' เพื่อให้ไม่โผล่ในปฏิทิน
#         new_task = Task(title=title, 
#                         due_date=datetime.now(), 
#                         status='General',  # <-- ตั้งเป็น General
#                         user_id=current_user.id)
#         db.session.add(new_task)
#         db.session.commit()
#         flash('Task added to list!', 'success')
#     return redirect(url_for('index'))

# @app.route('/toggle_status/<int:task_id>')
# @login_required
# def toggle_status(task_id):
#     task = Task.query.filter_by(id=task_id, user_id=current_user.id).first_or_404()
#     if task.status == 'Completed':
#         # ถ้าเคยเป็น Completed ให้กลับเป็นสถานะเดิม (ถ้าเป็น General ก็กลับเป็น General)
#         # แต่เพื่อความง่าย เราจะให้กลับเป็น Pending ก่อน (หรือคุณจะเลือกให้เป็น General ก็ได้ถ้ามันไม่มีวันที่)
#         # ในที่นี้ให้กลับเป็น Pending มาตรฐาน
#         task.status = 'Pending'
#     else:
#         task.status = 'Completed'
#     db.session.commit()
#     return redirect(url_for('index'))