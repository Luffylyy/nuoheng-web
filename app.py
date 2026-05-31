import os
from datetime import datetime
from functools import wraps

from flask import (
    Flask, render_template, request, redirect,
    url_for, flash, jsonify, send_from_directory, session
)
from werkzeug.utils import secure_filename

from config import SECRET_KEY, UPLOAD_FOLDER, PASSWORD
from database import get_db, init_db

app = Flask(__name__)

# Reverse proxy support (for Apache /nh path)
class ReverseProxied:
    def __init__(self, app):
        self.app = app
    def __call__(self, environ, start_response):
        script_name = environ.get('HTTP_X_FORWARDED_PREFIX', '')
        if script_name:
            environ['SCRIPT_NAME'] = script_name
            path_info = environ.get('PATH_INFO', '')
            if path_info.startswith(script_name):
                environ['PATH_INFO'] = path_info[len(script_name):]
        return self.app(environ, start_response)
app.wsgi_app = ReverseProxied(app.wsgi_app)
app.secret_key = SECRET_KEY
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'bmp', 'pdf'}

os.makedirs(UPLOAD_FOLDER, exist_ok=True)


# ─── Helpers ────────────────────────────────────────────────────────────────

def allowed_file(filename):
    return '.' in filename and \
        filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def save_upload(file):
    """Save uploaded file, return relative path."""
    if file and allowed_file(file.filename):
        filename = secure_filename(file.filename)
        # prefix with timestamp to avoid collision
        name, ext = os.path.splitext(filename)
        filename = f"{datetime.now().strftime('%Y%m%d%H%M%S')}_{name}{ext}"
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(filepath)
        return f"uploads/{filename}"
    return ''


def fmt_date(date_str):
    if date_str:
        return date_str[:10]
    return ''


# ─── Login / Auth ───────────────────────────────────────────────────────────

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get('logged_in'):
            return redirect(url_for('login', next=request.path))
        return f(*args, **kwargs)
    return decorated


@app.route('/login', methods=['GET', 'POST'])
def login():
    next_page = request.args.get('next', '/')
    if request.method == 'POST':
        if request.form.get('password') == PASSWORD:
            session['logged_in'] = True
            return redirect(next_page)
        flash('密码错误', 'danger')
    return render_template('login.html')


@app.route('/logout')
def logout():
    session.pop('logged_in', None)
    return redirect(url_for('login'))


# ─── Context ────────────────────────────────────────────────────────────────

@app.context_processor
def inject_now():
    return {'now': datetime.now()}


# ═══════════════════════════════════════════════════════════════════════════
#  DASHBOARD
# ═══════════════════════════════════════════════════════════════════════════

@app.route('/')
def index():
    db = get_db()
    container_count = db.execute("SELECT COUNT(*) FROM containers").fetchone()[0]
    partner_count = db.execute("SELECT COUNT(*) FROM partners").fetchone()[0]
    order_count = db.execute("SELECT COUNT(*) FROM sales_orders").fetchone()[0]
    pending_orders = db.execute(
        "SELECT COUNT(*) FROM sales_orders WHERE status='草稿'"
    ).fetchone()[0]
    confirmed_orders = db.execute(
        "SELECT COUNT(*) FROM sales_orders WHERE status='已确认'"
    ).fetchone()[0]
    # Inventory stats
    total_goods = db.execute("SELECT COUNT(*) FROM goods").fetchone()[0]
    total_stock_qty = db.execute(
        "SELECT COALESCE(SUM(quantity - sold_quantity),0) FROM goods"
    ).fetchone()[0]
    total_stock_value = db.execute(
        "SELECT COALESCE(SUM(purchase_price * (quantity - sold_quantity)),0) FROM goods"
    ).fetchone()[0]
    total_sales_amount = db.execute(
        "SELECT COALESCE(SUM(total_amount),0) FROM sales_orders WHERE status='已确认'"
    ).fetchone()[0]
    # Top stocked products
    # Partner groups
    partner_groups = db.execute("SELECT name as group_name FROM partner_groups ORDER BY name").fetchall()
    # Top stocked products
    top_stocked = db.execute("""
        SELECT g.name, g.spec, (g.quantity - g.sold_quantity) as remaining,
               g.purchase_price, c.container_no
        FROM goods g JOIN containers c ON g.container_id=c.id
        WHERE g.quantity > g.sold_quantity
        ORDER BY remaining DESC LIMIT 8
    """).fetchall()
    # Recent containers
    containers = db.execute(
        "SELECT * FROM containers ORDER BY created_at DESC LIMIT 5"
    ).fetchall()
    # Recent sales
    recent_sales = db.execute("""
        SELECT so.id, so.customer_name, so.total_amount, so.status, so.order_date,
               so.final_total
        FROM sales_orders so
        ORDER BY so.created_at DESC LIMIT 5
    """).fetchall()
    db.close()
    return render_template('index.html',
                           container_count=container_count,
                           partner_count=partner_count,
                           partner_groups=partner_groups,
                           order_count=order_count,
                           pending_orders=pending_orders,
                           confirmed_orders=confirmed_orders,
                           total_goods=total_goods,
                           total_stock_qty=total_stock_qty,
                           total_stock_value=total_stock_value,
                           total_sales_amount=total_sales_amount,
                           top_stocked=top_stocked,
                           containers=containers,
                           recent_sales=recent_sales)


# ═══════════════════════════════════════════════════════════════════════════
#  PARTNERS
# ═══════════════════════════════════════════════════════════════════════════

@app.route('/partners')
def partner_list():
    db = get_db()
    partners = db.execute(
        "SELECT p.*, (SELECT COUNT(DISTINCT cg.container_id) FROM group_members gm2 JOIN container_groups cg ON cg.group_id=gm2.group_id WHERE gm2.partner_id=p.id) as container_count FROM partners p ORDER BY p.name"
    ).fetchall()
    db.close()
    return render_template('partners/list.html', partners=partners)


@app.route('/partners/add', methods=['GET', 'POST'])
def partner_add():
    if request.method == 'POST':
        name = request.form['name'].strip()
        if not name:
            flash('请输入小组名称', 'danger')
            return render_template('partners/form.html')
        db = get_db()
        db.execute("INSERT INTO partners (name, phone, notes) VALUES (?, ?, ?)",
                   [name, request.form.get('phone', ''),
                    request.form.get('notes', '')])
        db.commit()
        db.close()
        flash('小组添加成功', 'success')
        return redirect(url_for('partner_list'))
    return render_template('partners/form.html')


@app.route('/partners/<int:id>/edit', methods=['GET', 'POST'])
def partner_edit(id):
    db = get_db()
    partner = db.execute("SELECT * FROM partners WHERE id=?", [id]).fetchone()
    if not partner:
        db.close()
        flash('小组不存在', 'danger')
        return redirect(url_for('partner_list'))
    if request.method == 'POST':
        name = request.form['name'].strip()
        if not name:
            flash('请输入小组名称', 'danger')
            return render_template('partners/form.html', partner=partner)
        db.execute("UPDATE partners SET name=?, phone=?, notes=? WHERE id=?",
                   [name, request.form.get('phone', ''),
                    request.form.get('notes', ''), id])
        db.commit()
        db.close()
        flash('小组信息已更新', 'success')
        return redirect(url_for('partner_list'))
    db.close()
    return render_template('partners/form.html', partner=partner)


@app.route('/partners/<int:id>/delete', methods=['POST'])
def partner_delete(id):
    db = get_db()
    db.execute("DELETE FROM partners WHERE id=?", [id])
    db.commit()
    db.close()
    flash('小组已删除', 'success')
    return redirect(url_for('partner_list'))


# ═══════════════════════════════════════════════════════════════════════════
#  PARTNER GROUPS
# ═══════════════════════════════════════════════════════════════════════════

@app.route('/groups')
def group_list():
    db = get_db()
    groups = db.execute("""
        SELECT pg.*,
               (SELECT GROUP_CONCAT(p.name, '、') FROM group_members gm JOIN partners p ON gm.partner_id=p.id WHERE gm.group_id=pg.id) as members_str,
               (SELECT COUNT(*) FROM group_members WHERE group_id=pg.id) as member_count,
               (SELECT COUNT(*) FROM container_groups WHERE group_id=pg.id) as container_count
        FROM partner_groups pg
        ORDER BY pg.name
    """).fetchall()
    db.close()
    return render_template('groups/list.html', groups=groups)


@app.route('/groups/add', methods=['GET', 'POST'])
def group_add():
    db = get_db()
    partners = db.execute("SELECT * FROM partners ORDER BY name").fetchall()
    if request.method == 'POST':
        name = request.form['name'].strip()
        if not name:
            flash('请输入小组名称', 'danger')
            db.close()
            return render_template('groups/form.html', partners=partners)
        cur = db.execute("INSERT INTO partner_groups (name) VALUES (?)", [name])
        gid = cur.lastrowid
        # Save members
        member_ids = request.form.getlist('member_ids[]')
        for pid in member_ids:
            if pid:
                try:
                    db.execute(
                        "INSERT INTO group_members (group_id, partner_id) VALUES (?, ?)",
                        [gid, int(pid)]
                    )
                except Exception:
                    pass
        db.commit()
        db.close()
        flash('小组创建成功', 'success')
        return redirect(url_for('group_list'))
    db.close()
    return render_template('groups/form.html', partners=partners)


@app.route('/groups/<int:id>/edit', methods=['GET', 'POST'])
def group_edit(id):
    db = get_db()
    group = db.execute("SELECT * FROM partner_groups WHERE id=?", [id]).fetchone()
    if not group:
        db.close()
        flash('小组不存在', 'danger')
        return redirect(url_for('group_list'))
    partners = db.execute("SELECT * FROM partners ORDER BY name").fetchall()
    selected_ids = {r['partner_id'] for r in db.execute(
        "SELECT partner_id FROM group_members WHERE group_id=?", [id]
    ).fetchall()}
    if request.method == 'POST':
        name = request.form['name'].strip()
        if not name:
            flash('请输入小组名称', 'danger')
            db.close()
            return render_template('groups/form.html', group=group, partners=partners, selected_ids=selected_ids)
        db.execute("UPDATE partner_groups SET name=? WHERE id=?", [name, id])
        # Update members
        db.execute("DELETE FROM group_members WHERE group_id=?", [id])
        member_ids = request.form.getlist('member_ids[]')
        for pid in member_ids:
            if pid:
                try:
                    db.execute(
                        "INSERT INTO group_members (group_id, partner_id) VALUES (?, ?)",
                        [id, int(pid)]
                    )
                except Exception:
                    pass
        db.commit()
        db.close()
        flash('小组已更新', 'success')
        return redirect(url_for('group_list'))
    db.close()
    return render_template('groups/form.html', group=group, partners=partners, selected_ids=selected_ids)


@app.route('/groups/<int:id>/delete', methods=['POST'])
def group_delete(id):
    db = get_db()
    # Check if group is used in any containers
    used = db.execute(
        "SELECT COUNT(*) FROM container_groups WHERE group_id=?", [id]
    ).fetchone()[0]
    if used > 0:
        db.close()
        flash('该小组已被分配到货柜，无法删除。请先移除货柜中的小组关联。', 'danger')
        return redirect(url_for('group_list'))
    db.execute("DELETE FROM partner_groups WHERE id=?", [id])
    db.commit()
    db.close()
    flash('小组已删除', 'success')
    return redirect(url_for('group_list'))
# ═══════════════════════════════════════════════════════════════════════════
#  CUSTOMERS
# ═══════════════════════════════════════════════════════════════════════════

@app.route('/customers')
def customer_list():
    db = get_db()
    customers = db.execute("""
        SELECT c.*,
               (SELECT COUNT(*) FROM sales_orders WHERE customer_id=c.id) as order_count,
               (SELECT COALESCE(SUM(final_total), 0) FROM sales_orders WHERE customer_id=c.id AND status='已确认') as total_sales
        FROM customers c
        ORDER BY c.name
    """).fetchall()
    db.close()
    return render_template('customers/list.html', customers=customers)


@app.route('/customers/add', methods=['GET', 'POST'])
def customer_add():
    if request.method == 'POST':
        name = request.form['name'].strip()
        if not name:
            flash('请输入客户名称', 'danger')
            return render_template('customers/form.html')
        db = get_db()
        db.execute("INSERT INTO customers (name, phone, notes) VALUES (?, ?, ?)",
                   [name, request.form.get('phone', ''),
                    request.form.get('notes', '')])
        db.commit()
        db.close()
        flash('客户添加成功', 'success')
        return redirect(url_for('customer_list'))
    return render_template('customers/form.html')


@app.route('/customers/<int:id>/edit', methods=['GET', 'POST'])
def customer_edit(id):
    db = get_db()
    customer = db.execute("SELECT * FROM customers WHERE id=?", [id]).fetchone()
    if not customer:
        db.close()
        flash('客户不存在', 'danger')
        return redirect(url_for('customer_list'))
    if request.method == 'POST':
        name = request.form['name'].strip()
        if not name:
            flash('请输入客户名称', 'danger')
            return render_template('customers/form.html', customer=customer)
        db.execute("UPDATE customers SET name=?, phone=?, notes=? WHERE id=?",
                   [name, request.form.get('phone', ''),
                    request.form.get('notes', ''), id])
        db.commit()
        db.close()
        flash('客户信息已更新', 'success')
        return redirect(url_for('customer_list'))
    db.close()
    return render_template('customers/form.html', customer=customer)


@app.route('/customers/<int:id>/delete', methods=['POST'])
def customer_delete(id):
    db = get_db()
    # Check if customer has orders
    count = db.execute(
        "SELECT COUNT(*) FROM sales_orders WHERE customer_id=?", [id]
    ).fetchone()[0]
    if count > 0:
        db.close()
        flash('该客户有关联的销售单，无法删除', 'danger')
        return redirect(url_for('customer_list'))
    db.execute("DELETE FROM customers WHERE id=?", [id])
    db.commit()
    db.close()
    flash('客户已删除', 'success')
    return redirect(url_for('customer_list'))


@app.route('/api/customers')
def api_customers():
    db = get_db()
    customers = db.execute("SELECT id, name, phone FROM customers ORDER BY name").fetchall()
    db.close()
    return jsonify([dict(c) for c in customers])
# ═══════════════════════════════════════════════════════════════════════════
#  SALESPEOPLE
# ═══════════════════════════════════════════════════════════════════════════

@app.route('/salespeople')
def salesperson_list():
    db = get_db()
    salespeople = db.execute("""
        SELECT sp.*,
               (SELECT COUNT(*) FROM sales_orders WHERE salesperson=sp.name) as order_count
        FROM salespeople sp
        ORDER BY sp.name
    """).fetchall()
    db.close()
    return render_template('salespeople/list.html', salespeople=salespeople)


@app.route('/salespeople/add', methods=['GET', 'POST'])
def salesperson_add():
    if request.method == 'POST':
        name = request.form['name'].strip()
        if not name:
            flash('请输入销售人姓名', 'danger')
            return render_template('salespeople/form.html')
        db = get_db()
        try:
            db.execute("INSERT INTO salespeople (name, phone, notes) VALUES (?, ?, ?)",
                       [name, request.form.get('phone', ''),
                        request.form.get('notes', '')])
            db.commit()
            db.close()
            flash('销售人添加成功', 'success')
            return redirect(url_for('salesperson_list'))
        except Exception:
            db.close()
            flash('该销售人已存在', 'danger')
            return render_template('salespeople/form.html')
    return render_template('salespeople/form.html')


@app.route('/salespeople/<int:id>/edit', methods=['GET', 'POST'])
def salesperson_edit(id):
    db = get_db()
    sp = db.execute("SELECT * FROM salespeople WHERE id=?", [id]).fetchone()
    if not sp:
        db.close()
        flash('销售人不存在', 'danger')
        return redirect(url_for('salesperson_list'))
    if request.method == 'POST':
        name = request.form['name'].strip()
        if not name:
            flash('请输入销售人姓名', 'danger')
            return render_template('salespeople/form.html', salesperson=sp)
        db.execute("UPDATE salespeople SET name=?, phone=?, notes=? WHERE id=?",
                   [name, request.form.get('phone', ''),
                    request.form.get('notes', ''), id])
        db.commit()
        db.close()
        flash('销售人信息已更新', 'success')
        return redirect(url_for('salesperson_list'))
    db.close()
    return render_template('salespeople/form.html', salesperson=sp)


@app.route('/salespeople/<int:id>/delete', methods=['POST'])
def salesperson_delete(id):
    db = get_db()
    sp = db.execute("SELECT name FROM salespeople WHERE id=?", [id]).fetchone()
    if not sp:
        db.close()
        flash('销售人不存在', 'danger')
        return redirect(url_for('salesperson_list'))
    count = db.execute(
        "SELECT COUNT(*) FROM sales_orders WHERE salesperson=?", [sp['name']]
    ).fetchone()[0]
    if count > 0:
        db.close()
        flash('该销售人有关联的销售单，无法删除', 'danger')
        return redirect(url_for('salesperson_list'))
    db.execute("DELETE FROM salespeople WHERE id=?", [id])
    db.commit()
    db.close()
    flash('销售人已删除', 'success')
    return redirect(url_for('salesperson_list'))


@app.route('/api/salespeople')
def api_salespeople():
    db = get_db()
    sp = db.execute("SELECT id, name FROM salespeople ORDER BY name").fetchall()
    db.close()
    return jsonify([dict(s) for s in sp])
# ═══════════════════════════════════════════════════════════════════════════
#  CONTAINERS
# ═══════════════════════════════════════════════════════════════════════════

@app.route('/containers')
def container_list():
    db = get_db()
    containers = db.execute("""
        SELECT c.*,
            (SELECT COUNT(*) FROM goods WHERE container_id=c.id) as goods_count,
            (SELECT SUM(quantity) FROM goods WHERE container_id=c.id) as total_qty,
            (SELECT SUM(purchase_price * quantity) FROM goods WHERE container_id=c.id) as goods_cost,
            (SELECT COALESCE(SUM(amount),0) FROM expenses WHERE container_id=c.id) as extra_cost,
            (SELECT GROUP_CONCAT(pg.name, '、')
             FROM container_groups cg JOIN partner_groups pg ON cg.group_id=pg.id
             WHERE cg.container_id=c.id) as groups_str
        FROM containers c
        ORDER BY c.created_at DESC
    """).fetchall()
    db.close()
    return render_template('containers/list.html', containers=containers)


@app.route('/containers/add', methods=['GET', 'POST'])
def container_add():
    db = get_db()
    groups = db.execute("SELECT pg.*, (SELECT GROUP_CONCAT(p.name, '、') FROM group_members gm JOIN partners p ON gm.partner_id=p.id WHERE gm.group_id=pg.id) as members_str FROM partner_groups pg ORDER BY pg.name").fetchall()
    if request.method == 'POST':
        no = request.form['container_no'].strip()
        if not no:
            no = request.form.get('arrival_date', datetime.now().strftime('%Y-%m-%d'))
        cur = db.execute(
            "INSERT INTO containers (container_no, arrival_date, status, notes) VALUES (?, ?, ?, ?)",
            [no, request.form.get('arrival_date', ''),
             request.form.get('status', '在途'), request.form.get('notes', '')]
        )
        cid = cur.lastrowid
        # save groups
        group_ids = request.form.getlist('group_ids[]')
        for gid in group_ids:
            if gid:
                try:
                    db.execute(
                        "INSERT INTO container_groups (container_id, group_id) VALUES (?, ?)",
                        [cid, int(gid)]
                    )
                except Exception:
                    pass
        db.commit()
        db.close()
        flash('货柜添加成功', 'success')
        return redirect(url_for('container_detail', id=cid))
    db.close()
    return render_template('containers/form.html', groups=groups)


@app.route('/containers/<int:id>')
def container_detail(id):
    db = get_db()
    container = db.execute("SELECT * FROM containers WHERE id=?", [id]).fetchone()
    if not container:
        db.close()
        flash('货柜不存在', 'danger')
        return redirect(url_for('container_list'))
    goods = db.execute(
        "SELECT * FROM goods WHERE container_id=? ORDER BY created_at",
        [id]
    ).fetchall()
    expenses = db.execute("""
        SELECT e.*, ec.name as category_name
        FROM expenses e JOIN expense_categories ec ON e.category_id=ec.id
        WHERE e.container_id=? ORDER BY e.date DESC, e.created_at DESC
    """, [id]).fetchall()
    groups = db.execute("""
        SELECT pg.id, pg.name,
               (SELECT GROUP_CONCAT(p.name, '、') FROM group_members gm JOIN partners p ON gm.partner_id=p.id WHERE gm.group_id=pg.id) as members_str
        FROM container_groups cg JOIN partner_groups pg ON cg.group_id=pg.id
        WHERE cg.container_id=? ORDER BY pg.name
    """, [id]).fetchall()
    categories = db.execute(
        "SELECT * FROM expense_categories ORDER BY sort_order, name"
    ).fetchall()
    # stats
    total_goods_cost = db.execute(
        "SELECT COALESCE(SUM(purchase_price * quantity),0) FROM goods WHERE container_id=?",
        [id]
    ).fetchone()[0]
    total_extra_cost = db.execute(
        "SELECT COALESCE(SUM(amount),0) FROM expenses WHERE container_id=?",
        [id]
    ).fetchone()[0]
    total_sold = db.execute(
        "SELECT COALESCE(SUM(sold_quantity),0) FROM goods WHERE container_id=?",
        [id]
    ).fetchone()[0]
    total_qty = db.execute(
        "SELECT COALESCE(SUM(quantity),0) FROM goods WHERE container_id=?",
        [id]
    ).fetchone()[0]
    # sales from this container
    sales_items = db.execute("""
        SELECT soi.id, soi.goods_id, soi.quantity, soi.unit_price, soi.subtotal, soi.pieces,
               so.id as order_id, so.customer_name, so.order_date, so.status as order_status,
               g.name as goods_name, g.spec
        FROM sales_order_items soi
        JOIN sales_orders so ON soi.order_id=so.id
        JOIN goods g ON soi.goods_id=g.id
        WHERE soi.container_id=? AND so.status='已确认'
        ORDER BY so.order_date DESC
    """, [id]).fetchall()
    db.close()
    return render_template('containers/detail.html',
                           container=container, goods=goods,
                           expenses=expenses, groups=groups,
                           categories=categories,
                           total_goods_cost=total_goods_cost,
                           total_extra_cost=total_extra_cost,
                           total_sold=total_sold, total_qty=total_qty,
                           sales_items=sales_items)


@app.route('/containers/<int:id>/edit', methods=['GET', 'POST'])
def container_edit(id):
    db = get_db()
    container = db.execute("SELECT * FROM containers WHERE id=?", [id]).fetchone()
    if not container:
        db.close()
        flash('货柜不存在', 'danger')
        return redirect(url_for('container_list'))
    groups = db.execute("SELECT pg.*, (SELECT GROUP_CONCAT(p.name, '、') FROM group_members gm JOIN partners p ON gm.partner_id=p.id WHERE gm.group_id=pg.id) as members_str FROM partner_groups pg ORDER BY pg.name").fetchall()
    selected = db.execute(
        "SELECT group_id FROM container_groups WHERE container_id=?", [id]
    ).fetchall()
    selected_ids = {s['group_id'] for s in selected}
    if request.method == 'POST':
        no = request.form.get('container_no', '').strip()
        if not no:
            no = request.form.get('arrival_date', '')
        db.execute(
            "UPDATE containers SET container_no=?, arrival_date=?, status=?, notes=? WHERE id=?",
            [no, request.form.get('arrival_date', ''),
             request.form.get('status', '在途'), request.form.get('notes', ''), id]
        )
        db.execute("DELETE FROM container_groups WHERE container_id=?", [id])
        group_ids = request.form.getlist('group_ids[]')
        for gid in group_ids:
            if gid:
                try:
                    db.execute(
                        "INSERT INTO container_groups (container_id, group_id) VALUES (?, ?)",
                        [id, int(gid)]
                    )
                except Exception:
                    pass
        db.commit()
        db.close()
        flash('货柜已更新', 'success')
        return redirect(url_for('container_detail', id=id))
    db.close()
    return render_template('containers/form.html',
                           container=container, groups=groups,
                           selected_ids=selected_ids)


@app.route('/containers/<int:id>/delete', methods=['POST'])
def container_delete(id):
    db = get_db()
    # Check if any goods from this container have been sold
    sold = db.execute("""
        SELECT COUNT(*) FROM sales_order_items soi
        JOIN goods g ON soi.goods_id=g.id
        WHERE g.container_id=?
    """, [id]).fetchone()[0]
    if sold > 0:
        db.close()
        flash('该货柜已有销售记录，无法删除。请先删除关联的销售单。', 'danger')
        return redirect(url_for('container_detail', id=id))
    db.execute("DELETE FROM containers WHERE id=?", [id])
    db.commit()
    db.close()
    flash('货柜已删除', 'success')
    return redirect(url_for('container_list'))


@app.route('/containers/<int:id>/status', methods=['POST'])
def container_status(id):
    status = request.form.get('status', '在途')
    db = get_db()
    db.execute("UPDATE containers SET status=? WHERE id=?", [status, id])
    db.commit()
    db.close()
    return redirect(url_for('container_detail', id=id))


# ─── Goods (nested under container) ─────────────────────────────────────────

@app.route('/containers/<int:cid>/goods/add-page', methods=['GET', 'POST'])
def goods_add_page(cid):
    """Dedicated page for adding goods to a container."""
    db = get_db()
    container = db.execute("SELECT * FROM containers WHERE id=?", [cid]).fetchone()
    if not container:
        db.close()
        flash('货柜不存在', 'danger')
        return redirect(url_for('container_list'))
    if request.method == 'POST':
        name = request.form['name'].strip()
        if not name:
            flash('请输入货物名称', 'danger')
            db.close()
            return render_template('containers/add_goods.html', container=container)
        image_path = save_upload(request.files.get('image'))
        db.execute(
            "INSERT INTO goods (container_id, name, spec, purchase_price, quantity, notes, image_path) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [cid, name, request.form.get('spec', ''),
             float(request.form.get('purchase_price', 0) or 0),
             int(request.form.get('quantity', 0) or 0),
             request.form.get('notes', ''), image_path]
        )
        db.commit()
        db.close()
        flash('货物添加成功', 'success')
        return redirect(url_for('container_detail', id=cid))
    db.close()
    return render_template('containers/add_goods.html', container=container)


@app.route('/containers/<int:cid>/goods/add', methods=['POST'])
def goods_add(cid):
    name = request.form['name'].strip()
    if not name:
        flash('请输入货物名称', 'danger')
        return redirect(url_for('container_detail', id=cid))
    db = get_db()
    image_path = save_upload(request.files.get('image'))
    db.execute(
        "INSERT INTO goods (container_id, name, spec, purchase_price, quantity, notes, image_path) VALUES (?, ?, ?, ?, ?, ?, ?)",
        [cid, name, request.form.get('spec', ''),
         float(request.form.get('purchase_price', 0) or 0),
         int(request.form.get('quantity', 0) or 0),
         request.form.get('notes', ''), image_path]
    )
    db.commit()
    db.close()
    flash('货物添加成功', 'success')
    return redirect(url_for('container_detail', id=cid))


@app.route('/containers/<int:cid>/goods/<int:gid>/edit', methods=['POST'])
def goods_edit(cid, gid):
    db = get_db()
    image = request.files.get('image')
    if image and image.filename:
        image_path = save_upload(image)
    else:
        image_path = request.form.get('existing_image', '')
    db.execute(
        "UPDATE goods SET name=?, spec=?, purchase_price=?, quantity=?, notes=?, image_path=? WHERE id=?",
        [request.form['name'], request.form.get('spec', ''),
         float(request.form.get('purchase_price', 0) or 0),
         int(request.form.get('quantity', 0) or 0),
         request.form.get('notes', ''), image_path, gid]
    )
    db.commit()
    db.close()
    flash('货物已更新', 'success')
    return redirect(url_for('container_detail', id=cid))


@app.route('/containers/<int:cid>/goods/<int:gid>/delete', methods=['POST'])
def goods_delete(cid, gid):
    db = get_db()
    goods = db.execute("SELECT * FROM goods WHERE id=?", [gid]).fetchone()
    if not goods:
        db.close()
        flash('货物不存在', 'danger')
        return redirect(url_for('container_detail', id=cid))
    # Check if goods are referenced in any sales order
    refs = db.execute(
        "SELECT COUNT(*) FROM sales_order_items WHERE goods_id=?", [gid]
    ).fetchone()[0]
    if refs > 0 or goods['sold_quantity'] > 0:
        db.close()
        flash('该货物已有销售记录，无法删除。', 'danger')
        return redirect(url_for('container_detail', id=cid))
    db.execute("DELETE FROM goods WHERE id=?", [gid])
    db.commit()
    db.close()
    flash('货物已删除', 'success')
    return redirect(url_for('container_detail', id=cid))


# ─── Expenses (nested under container) ──────────────────────────────────────

@app.route('/containers/<int:cid>/expenses/add-page', methods=['GET', 'POST'])
def expense_add_page(cid):
    """Dedicated page for adding expenses to a container."""
    db = get_db()
    container = db.execute("SELECT * FROM containers WHERE id=?", [cid]).fetchone()
    if not container:
        db.close()
        flash('货柜不存在', 'danger')
        return redirect(url_for('container_list'))
    categories = db.execute(
        "SELECT * FROM expense_categories ORDER BY sort_order, name"
    ).fetchall()
    if request.method == 'POST':
        category_id = request.form.get('category_id')
        amount = request.form.get('amount', '0')
        if not category_id or not amount:
            flash('请选择费用类别并填写金额', 'danger')
            db.close()
            return render_template('containers/add_expense.html',
                                   container=container, categories=categories)
        image_path = ''
        if 'image_file' in request.files:
            file = request.files['image_file']
            if file.filename:
                image_path = save_upload(file)
        db.execute(
            "INSERT INTO expenses (container_id, category_id, amount, date, notes, image_path, status) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [cid, int(category_id), float(amount),
             request.form.get('date', ''),
             request.form.get('notes', ''),
             image_path, request.form.get('status', '待处理')]
        )
        expense_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]
        # Sync to company_expenses (silently skip on error)
        try:
            cat_name = db.execute("SELECT name FROM expense_categories WHERE id=?", [int(category_id)]).fetchone()
            if cat_name:
                cec = db.execute("SELECT id FROM company_expense_categories WHERE name=?", [cat_name['name']]).fetchone()
                if not cec:
                    cur = db.execute("INSERT INTO company_expense_categories (name, sort_order) VALUES (?, 0)", [cat_name['name']])
                    cec_id = cur.lastrowid
                else:
                    cec_id = cec['id']
                # Look up container's partner groups
                cg = db.execute("SELECT group_id FROM container_groups WHERE container_id=?", [cid]).fetchone()
                group_id = cg['group_id'] if cg else None
                db.execute(
                    "INSERT INTO company_expenses (category_id, amount, date, notes, image_path, container_expense_id, group_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    [cec_id, float(amount), request.form.get('date', ''),
                     request.form.get('notes', ''), image_path, expense_id, group_id]
                )
        except Exception as e:
            print(f"Sync to company_expenses failed: {e}")
        db.commit()
        db.close()
        flash('费用添加成功', 'success')
        return redirect(url_for('container_detail', id=cid))
    db.close()
    return render_template('containers/add_expense.html',
                           container=container, categories=categories)


@app.route('/containers/<int:cid>/expenses/add', methods=['POST'])
def expense_add(cid):
    category_id = request.form.get('category_id')
    amount = request.form.get('amount', '0')
    if not category_id or not amount:
        flash('请选择费用类别并填写金额', 'danger')
        return redirect(url_for('container_detail', id=cid))
    image_path = ''
    if 'image_file' in request.files:
        file = request.files['image_file']
        if file.filename:
            image_path = save_upload(file)
    db = get_db()
    db.execute(
        "INSERT INTO expenses (container_id, category_id, amount, date, notes, image_path, status) VALUES (?, ?, ?, ?, ?, ?, ?)",
        [cid, int(category_id), float(amount),
         request.form.get('date', ''),
         request.form.get('notes', ''),
         image_path, request.form.get('status', '待处理')]
    )
    expense_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    # Sync to company_expenses (silently skip on error)
    try:
        cat_name = db.execute("SELECT name FROM expense_categories WHERE id=?", [int(category_id)]).fetchone()
        if cat_name:
            cec = db.execute("SELECT id FROM company_expense_categories WHERE name=?", [cat_name['name']]).fetchone()
            if not cec:
                cur = db.execute("INSERT INTO company_expense_categories (name, sort_order) VALUES (?, 0)", [cat_name['name']])
                cec_id = cur.lastrowid
            else:
                cec_id = cec['id']
            # Look up container's partner groups
            cg = db.execute("SELECT group_id FROM container_groups WHERE container_id=?", [cid]).fetchone()
            group_id = cg['group_id'] if cg else None
            db.execute(
                "INSERT INTO company_expenses (category_id, amount, date, notes, image_path, container_expense_id, group_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
                [cec_id, float(amount), request.form.get('date', ''),
                 request.form.get('notes', ''), image_path, expense_id, group_id]
            )
    except Exception as e:
        print(f"Sync to company_expenses failed: {e}")
    db.commit()
    db.close()
    flash('费用添加成功', 'success')
    return redirect(url_for('container_detail', id=cid))


@app.route('/containers/<int:cid>/expenses/<int:eid>/delete', methods=['POST'])
def expense_delete(cid, eid):
    db = get_db()
    expense = db.execute("SELECT * FROM expenses WHERE id=?", [eid]).fetchone()
    if expense and expense['image_path']:
        img_path = os.path.join(app.config['UPLOAD_FOLDER'],
                                os.path.basename(expense['image_path']))
        if os.path.exists(img_path):
            os.remove(img_path)
    db.execute("DELETE FROM expenses WHERE id=?", [eid])
    # Also delete synced company expense
    db.execute("DELETE FROM company_expenses WHERE container_expense_id=?", [eid])
    db.commit()
    db.close()
    flash('费用已删除', 'success')
    return redirect(url_for('container_detail', id=cid))


@app.route('/containers/<int:cid>/expenses/<int:eid>/status', methods=['POST'])
def expense_status(cid, eid):
    status = request.form.get('status', '待处理')
    db = get_db()
    db.execute("UPDATE expenses SET status=? WHERE id=?", [status, eid])
    db.commit()
    db.close()
    return redirect(url_for('container_detail', id=cid))




# ═══════════════════════════════════════════════════════════════════════════
#  COMPANY EXPENSES (公司开支)
# ═══════════════════════════════════════════════════════════════════════════

@app.route('/company-expenses')
@login_required
def company_expenses_list():
    db = get_db()
    date_from = request.args.get('date_from', '')
    date_to = request.args.get('date_to', '')
    category_id = request.args.get('category_id', '')
    query = """
        SELECT ce.*, cec.name as category_name, pg.name as group_name
        FROM company_expenses ce
        LEFT JOIN company_expense_categories cec ON ce.category_id=cec.id
        LEFT JOIN partner_groups pg ON ce.group_id=pg.id
        WHERE 1=1
    """
    params = []
    if date_from:
        query += " AND ce.date >= ?"
        params.append(date_from)
    if date_to:
        query += " AND ce.date <= ?"
        params.append(date_to)
    if category_id:
        query += " AND ce.category_id = ?"
        params.append(int(category_id))
    query += " ORDER BY ce.date DESC, ce.created_at DESC"
    expenses = db.execute(query, params).fetchall()
    total_amount = sum(e['amount'] for e in expenses) if expenses else 0
    # Per-category totals
    cat_totals = {}
    for e in expenses:
        cat = e['category_name'] or '未分类'
        cat_totals[cat] = cat_totals.get(cat, 0) + e['amount']
    categories = db.execute(
        "SELECT * FROM company_expense_categories ORDER BY sort_order, name"
    ).fetchall()
    groups = db.execute("SELECT * FROM partner_groups ORDER BY name").fetchall()
    db.close()
    return render_template('company_expenses/list.html',
                           expenses=expenses,
                           total_amount=total_amount,
                           cat_totals=cat_totals,
                           categories=categories,
                           groups=groups,
                           date_from=date_from,
                           date_to=date_to,
                           category_id=category_id)


@app.route('/company-expenses/add', methods=['GET', 'POST'])
@login_required
def company_expense_add():
    db = get_db()
    categories = db.execute(
        "SELECT * FROM company_expense_categories ORDER BY sort_order, name"
    ).fetchall()
    groups = db.execute("SELECT * FROM partner_groups ORDER BY name").fetchall()
    if request.method == 'POST':
        category_id = request.form.get('category_id', '').strip()
        amount = request.form.get('amount', '').strip()
        date = request.form.get('date', datetime.now().strftime('%Y-%m-%d'))
        notes = request.form.get('notes', '')
        group_id = request.form.get('group_id', '')
        if not category_id or not amount:
            flash('请填写类别和金额', 'danger')
            db.close()
            return render_template('company_expenses/form.html',
                                   categories=categories, groups=groups,
                                   today=datetime.now().strftime('%Y-%m-%d'))
        # Handle image upload
        image_path = ''
        if 'image' in request.files:
            image_path = save_upload(request.files['image'])
        db.execute(
            "INSERT INTO company_expenses (category_id, amount, date, notes, image_path, group_id) VALUES (?, ?, ?, ?, ?, ?)",
            [int(category_id), float(amount), date, notes, image_path,
             int(group_id) if group_id else None]
        )
        db.commit()
        db.close()
        flash('开支已添加', 'success')
        return redirect(url_for('company_expenses_list'))
    db.close()
    return render_template('company_expenses/form.html',
                           categories=categories, groups=groups,
                           today=datetime.now().strftime('%Y-%m-%d'))


@app.route('/company-expenses/<int:id>/edit', methods=['GET', 'POST'])
@login_required
def company_expense_edit(id):
    db = get_db()
    expense = db.execute("SELECT * FROM company_expenses WHERE id=?", [id]).fetchone()
    if not expense:
        db.close()
        flash('开支记录不存在', 'danger')
        return redirect(url_for('company_expenses_list'))
    categories = db.execute(
        "SELECT * FROM company_expense_categories ORDER BY sort_order, name"
    ).fetchall()
    groups = db.execute("SELECT * FROM partner_groups ORDER BY name").fetchall()
    if request.method == 'POST':
        category_id = request.form.get('category_id', '').strip()
        amount = request.form.get('amount', '').strip()
        date = request.form.get('date', expense['date'])
        notes = request.form.get('notes', '')
        group_id = request.form.get('group_id', '')
        if not category_id or not amount:
            flash('请填写类别和金额', 'danger')
            db.close()
            return render_template('company_expenses/form.html',
                                   expense=expense, categories=categories,
                                   groups=groups,
                                   today=datetime.now().strftime('%Y-%m-%d'))
        image_path = expense['image_path'] or ''
        if 'image' in request.files and request.files['image'].filename:
            image_path = save_upload(request.files['image'])
        db.execute(
            "UPDATE company_expenses SET category_id=?, amount=?, date=?, notes=?, image_path=?, group_id=? WHERE id=?",
            [int(category_id), float(amount), date, notes, image_path,
             int(group_id) if group_id else None, id]
        )
        db.commit()
        db.close()
        flash('开支已更新', 'success')
        return redirect(url_for('company_expenses_list'))
    db.close()
    return render_template('company_expenses/form.html',
                           expense=expense, categories=categories,
                           groups=groups,
                           today=datetime.now().strftime('%Y-%m-%d'))


@app.route('/company-expenses/<int:id>/delete', methods=['POST'])
@login_required
def company_expense_delete(id):
    db = get_db()
    expense = db.execute("SELECT * FROM company_expenses WHERE id=?", [id]).fetchone()
    if expense and expense['image_path']:
        img_path = os.path.join(UPLOAD_FOLDER, os.path.basename(expense['image_path']))
        if os.path.exists(img_path):
            os.remove(img_path)
    db.execute("DELETE FROM company_expenses WHERE id=?", [id])
    db.commit()
    db.close()
    flash('开支已删除', 'success')
    return redirect(url_for('company_expenses_list'))

# ═══════════════════════════════════════════════════════════════════════════
#  EXPENSE CATEGORIES (presets management)
# ═══════════════════════════════════════════════════════════════════════════

@app.route('/expense-categories')
def expense_categories():
    db = get_db()
    cats = db.execute(
        "SELECT * FROM company_expense_categories ORDER BY sort_order, name"
    ).fetchall()
    db.close()
    return render_template('expense_categories.html', categories=cats)


@app.route('/expense-categories/add', methods=['POST'])
def expense_category_add():
    name = request.form['name'].strip()
    if not name:
        flash('请输入类别名称', 'danger')
        return redirect(url_for('expense_categories'))
    db = get_db()
    try:
        db.execute(
            "INSERT INTO company_expense_categories (name, sort_order) VALUES (?, ?)",
            [name, int(request.form.get('sort_order', 0) or 0)]
        )
        db.commit()
        flash('类别添加成功', 'success')
    except Exception:
        flash('类别名称已存在', 'danger')
    db.close()
    return redirect(url_for('expense_categories'))


@app.route('/expense-categories/<int:id>/delete', methods=['POST'])
def expense_category_delete(id):
    db = get_db()
    # check if any expenses use this category
    used = db.execute(
        "SELECT COUNT(*) FROM expenses WHERE category_id=?", [id]
    ).fetchone()[0]
    if used > 0:
        flash('该类别下已有费用记录，无法删除', 'danger')
    else:
        db.execute("DELETE FROM company_expense_categories WHERE id=?", [id])
        db.commit()
        flash('类别已删除', 'success')
    db.close()
    return redirect(url_for('expense_categories'))


# ═══════════════════════════════════════════════════════════════════════════
#  SALES ORDERS
# ═══════════════════════════════════════════════════════════════════════════

@app.route('/sales')
def sales_list():
    db = get_db()
    orders = db.execute("""
        SELECT so.*,
            (SELECT COUNT(*) FROM sales_order_items WHERE order_id=so.id) as item_count,
            (SELECT GROUP_CONCAT(g.name || '(' || ROUND(soi.quantity,1) || 'kg)', '、')
             FROM sales_order_items soi JOIN goods g ON soi.goods_id=g.id
             WHERE soi.order_id=so.id) as goods_summary
        FROM sales_orders so
        ORDER BY so.created_at DESC
    """).fetchall()
    db.close()
    return render_template('sales/list.html', orders=orders)


@app.route('/sales/add', methods=['GET', 'POST'])
def sales_add():
    db = get_db()
    if request.method == 'POST':
        customer = request.form['customer_name'].strip()
        if not customer:
            flash('请输入客户名称', 'danger')
            db.close()
            return redirect(url_for('sales_add'))
        # Auto-create customer if not exists
        try:
            existing = db.execute("SELECT id FROM customers WHERE name=?", [customer]).fetchone()
            if not existing:
                db.execute("INSERT INTO customers (name) VALUES (?)", [customer])
                db.commit()
        except Exception:
            pass
        order_date = request.form.get('order_date',
                                      datetime.now().strftime('%Y-%m-%d'))
        notes = request.form.get('notes', '')
        salesperson = request.form.get('salesperson', '').strip()
        if not salesperson:
            salesperson = request.form.get('salesperson_select', '').strip()
        if not salesperson or salesperson == '__custom__':
            salesperson = '公司'
        # Auto-sync salesperson name to salespeople table
        if salesperson and salesperson != '公司':
            existing = db.execute("SELECT id FROM salespeople WHERE name=?", [salesperson]).fetchone()
            if not existing:
                try:
                    db.execute("INSERT INTO salespeople (name) VALUES (?)", [salesperson])
                except Exception:
                    pass
        cur = db.execute(
            "INSERT INTO sales_orders (customer_name, order_date, notes, status, salesperson) VALUES (?, ?, ?, '草稿', ?)",
            [customer, order_date, notes, salesperson]
        )
        oid = cur.lastrowid
        # save order items
        goods_ids = request.form.getlist('goods_id[]')
        weights = request.form.getlist('weight[]')
        pieces_list = request.form.getlist('pieces[]')
        units = request.form.getlist('unit[]')
        prices = request.form.getlist('unit_price[]')
        container_ids = request.form.getlist('container_id[]')
        total = 0
        has_error = False
        for gid, w, pcs, unit, up, cid in zip(goods_ids, weights, pieces_list, units, prices, container_ids):
            if gid and w and up:
                w = float(w)
                pcs = int(pcs or 0)
                up = float(up)
                if w <= 0 or up <= 0:
                    continue
                # Check stock availability (using weight as quantity)
                goods_row = db.execute(
                    "SELECT name, quantity, sold_quantity FROM goods WHERE id=?",
                    [int(gid)]
                ).fetchone()
                if not goods_row:
                    continue
                available = goods_row['quantity'] - goods_row['sold_quantity']
                if w > available:
                    flash(f"货物「{goods_row['name']}」库存不足（需求{w}kg，可用{available}kg）", 'danger')
                    has_error = True
                    continue
                subtotal = w * up
                db.execute(
                    "INSERT INTO sales_order_items (order_id, goods_id, container_id, quantity, unit_price, subtotal, pieces, unit) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    [oid, int(gid), int(cid), w, up, subtotal, pcs, unit]
                )
                total += subtotal
        if has_error and total == 0:
            db.execute("DELETE FROM sales_orders WHERE id=?", [oid])
            db.commit()
            db.close()
            flash('销售单创建失败：所有货物均库存不足', 'danger')
            return redirect(url_for('sales_add'))
        db.execute("UPDATE sales_orders SET total_amount=?, final_total=? WHERE id=?",
                   [total, total, oid])
        db.commit()
        db.close()
        flash('销售单已创建', 'success')
        return redirect(url_for('sales_detail', id=oid))

    # GET: show form - list all containers with unsold goods
    customers = db.execute("SELECT * FROM customers ORDER BY name").fetchall()
    salespeople = db.execute("SELECT id, name FROM salespeople ORDER BY name").fetchall()
    containers = db.execute("""
        SELECT c.* FROM containers c WHERE c.status != '已售罄'
        ORDER BY c.arrival_date DESC, c.created_at DESC
    """).fetchall()
    goods_list = {}
    for c in containers:
        items = db.execute("""
            SELECT * FROM goods WHERE container_id=? AND quantity > sold_quantity
            ORDER BY name
        """, [c['id']]).fetchall()
        if items:
            goods_list[c['id']] = items
    db.close()
    return render_template('sales/form.html',
                           containers=containers, goods_list=goods_list, customers=customers, salespeople=salespeople)


@app.route('/sales/<int:id>/edit', methods=['GET', 'POST'])
@login_required
def sales_edit(id):
    db = get_db()
    order = db.execute("SELECT * FROM sales_orders WHERE id=?", [id]).fetchone()
    if not order:
        db.close()
        flash('销售单不存在', 'danger')
        return redirect(url_for('sales_list'))
    if order['status'] != '草稿':
        db.close()
        flash('只能编辑草稿状态的销售单', 'warning')
        return redirect(url_for('sales_detail', id=id))

    if request.method == 'POST':
        customer = request.form['customer_name'].strip()
        if not customer:
            flash('请输入客户名称', 'danger')
            db.close()
            return redirect(url_for('sales_edit', id=id))
        # Auto-create customer if not exists
        try:
            existing = db.execute("SELECT id FROM customers WHERE name=?", [customer]).fetchone()
            if not existing:
                db.execute("INSERT INTO customers (name) VALUES (?)", [customer])
                db.commit()
        except Exception:
            pass
        order_date = request.form.get('order_date',
                                      datetime.now().strftime('%Y-%m-%d'))
        notes = request.form.get('notes', '')
        salesperson = request.form.get('salesperson', '').strip()
        if not salesperson:
            salesperson = request.form.get('salesperson_select', '').strip()
        if not salesperson or salesperson == '__custom__':
            salesperson = '公司'
        # Auto-sync salesperson name to salespeople table
        if salesperson and salesperson != '公司':
            existing = db.execute("SELECT id FROM salespeople WHERE name=?", [salesperson]).fetchone()
            if not existing:
                try:
                    db.execute("INSERT INTO salespeople (name) VALUES (?)", [salesperson])
                except Exception:
                    pass
        db.execute(
            "UPDATE sales_orders SET customer_name=?, order_date=?, notes=?, salesperson=? WHERE id=?",
            [customer, order_date, notes, salesperson, id]
        )
        # Replace all items
        db.execute("DELETE FROM sales_order_items WHERE order_id=?", [id])
        goods_ids = request.form.getlist('goods_id[]')
        weights = request.form.getlist('weight[]')
        pieces_list = request.form.getlist('pieces[]')
        units = request.form.getlist('unit[]')
        prices = request.form.getlist('unit_price[]')
        container_ids = request.form.getlist('container_id[]')
        total = 0
        has_error = False
        for gid, w, pcs, unit, up, cid in zip(goods_ids, weights, pieces_list, units, prices, container_ids):
            if gid and w and up:
                w = float(w)
                pcs = int(pcs or 0)
                up = float(up)
                if w <= 0 or up <= 0:
                    continue
                goods_row = db.execute(
                    "SELECT name, quantity, sold_quantity FROM goods WHERE id=?",
                    [int(gid)]
                ).fetchone()
                if not goods_row:
                    continue
                available = goods_row['quantity'] - goods_row['sold_quantity']
                if w > available:
                    flash(f"货物「{goods_row['name']}」库存不足（需求{w}kg，可用{available}kg）", 'danger')
                    has_error = True
                    continue
                subtotal = w * up
                db.execute(
                    "INSERT INTO sales_order_items (order_id, goods_id, container_id, quantity, unit_price, subtotal, pieces, unit) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    [id, int(gid), int(cid), w, up, subtotal, pcs, unit]
                )
                total += subtotal
        if has_error and total == 0:
            db.execute("DELETE FROM sales_orders WHERE id=?", [id])
            db.commit()
            db.close()
            flash('编辑失败：所有货物均库存不足', 'danger')
            return redirect(url_for('sales_list'))
        db.execute("UPDATE sales_orders SET total_amount=?, final_total=? WHERE id=?",
                   [total, total, id])
        db.commit()
        db.close()
        flash('销售单已更新', 'success')
        return redirect(url_for('sales_detail', id=id))

    # GET: show edit form with pre-filled data
    existing_items = db.execute("""
        SELECT soi.*, g.name as goods_name, g.spec, g.purchase_price,
               c.container_no
        FROM sales_order_items soi
        JOIN goods g ON soi.goods_id=g.id
        JOIN containers c ON soi.container_id=c.id
        WHERE soi.order_id=?
        ORDER BY c.container_no, g.name
    """, [id]).fetchall()
    selected_set = set()
    selected_details = {}
    for item in existing_items:
        key = f"{item['container_id']}_{item['goods_id']}"
        selected_set.add(key)
        selected_details[key] = {
            'quantity': item['quantity'],
            'pieces': item['pieces'],
            'unit': item['unit'] or '',
            'unit_price': item['unit_price']
        }
    customers = db.execute("SELECT * FROM customers ORDER BY name").fetchall()
    salespeople = db.execute("SELECT id, name FROM salespeople ORDER BY name").fetchall()
    containers = db.execute("""
        SELECT c.* FROM containers c WHERE c.status != '已售罄'
        ORDER BY c.arrival_date DESC, c.created_at DESC
    """).fetchall()
    goods_list = {}
    for c in containers:
        items = db.execute("""
            SELECT * FROM goods WHERE container_id=? AND quantity > sold_quantity
            ORDER BY name
        """, [c['id']]).fetchall()
        if items:
            goods_list[c['id']] = items
    db.close()
    return render_template('sales/form.html',
                           containers=containers, goods_list=goods_list, customers=customers, salespeople=salespeople,
                           order=order, existing_items=existing_items,
                           selected_set=selected_set,
                           selected_details=selected_details,
                           edit_mode=True)



@app.route('/sales/<int:id>')
def sales_detail(id):
    db = get_db()
    order = db.execute("SELECT * FROM sales_orders WHERE id=?", [id]).fetchone()
    if not order:
        db.close()
        flash('销售单不存在', 'danger')
        return redirect(url_for('sales_list'))
    items = db.execute("""
        SELECT soi.*, g.name as goods_name, g.spec, g.purchase_price,
               c.container_no
        FROM sales_order_items soi
        JOIN goods g ON soi.goods_id=g.id
        JOIN containers c ON soi.container_id=c.id
        WHERE soi.order_id=?
        ORDER BY c.container_no, g.name
    """, [id]).fetchall()
    db.close()
    return render_template('sales/detail.html', order=order, items=items,
                           effective_total=order['final_total'] if order['final_total'] is not None else order['total_amount'])


@app.route('/sales/<int:id>/confirm', methods=['POST'])
def sales_confirm(id):
    db = get_db()
    order = db.execute("SELECT * FROM sales_orders WHERE id=?", [id]).fetchone()
    if not order:
        db.close()
        flash('销售单不存在', 'danger')
        return redirect(url_for('sales_list'))
    if order['status'] == '已确认':
        db.close()
        flash('该销售单已经确认过了', 'warning')
        return redirect(url_for('sales_detail', id=id))
    # Update order status
    db.execute(
        "UPDATE sales_orders SET status='已确认', confirmed_at=? WHERE id=?",
        [datetime.now().isoformat(), id]
    )
    # Check stock and update goods sold_quantity
    items = db.execute("""
        SELECT soi.id, soi.goods_id, soi.quantity as order_qty,
               g.name as gname, g.quantity as stock_qty, g.sold_quantity
        FROM sales_order_items soi
        JOIN goods g ON soi.goods_id=g.id
        WHERE soi.order_id=?
    """, [id]).fetchall()
    oversold = []
    for item in items:
        available = item['stock_qty'] - item['sold_quantity']
        if item['order_qty'] > available:
            oversold.append(f"{item['gname']}(需求{item['order_qty']}，可用{available})")
        else:
            db.execute(
                "UPDATE goods SET sold_quantity = sold_quantity + ? WHERE id=?",
                [item['order_qty'], item['goods_id']]
            )
    if oversold:
        db.commit()
        db.close()
        flash(f"以下货物库存不足，确认失败：{'；'.join(oversold)}", 'danger')
        return redirect(url_for('sales_detail', id=id))
    db.commit()
    db.close()
    flash('销售单已确认，数据已纳入统计', 'success')
    return redirect(url_for('sales_detail', id=id))


@app.route('/sales/<int:id>/unconfirm', methods=['POST'])
def sales_unconfirm(id):
    """Revert a confirmed order back to draft."""
    db = get_db()
    order = db.execute("SELECT * FROM sales_orders WHERE id=?", [id]).fetchone()
    if not order:
        db.close()
        flash('销售单不存在', 'danger')
        return redirect(url_for('sales_list'))
    if order['status'] != '已确认':
        db.close()
        flash('只有已确认的销售单才能取消确认', 'warning')
        return redirect(url_for('sales_detail', id=id))
    # Revert sold_quantity
    items = db.execute(
        "SELECT * FROM sales_order_items WHERE order_id=?", [id]
    ).fetchall()
    for item in items:
        # Check that we don't go negative
        db.execute(
            "UPDATE goods SET sold_quantity = MAX(0, sold_quantity - ?) WHERE id=? AND sold_quantity >= ?",
            [item['quantity'], item['goods_id'], item['quantity']]
        )
    db.execute(
        "UPDATE sales_orders SET status='草稿', confirmed_at=NULL WHERE id=?",
        [id]
    )
    db.commit()
    db.close()
    flash('销售单已取消确认，库存已恢复', 'success')
    return redirect(url_for('sales_detail', id=id))


@app.route('/sales/<int:id>/delete', methods=['POST'])
def sales_delete(id):
    db = get_db()
    # If confirmed, revert sold_quantity first
    order = db.execute("SELECT * FROM sales_orders WHERE id=?", [id]).fetchone()
    if order and order['status'] == '已确认':
        items = db.execute(
            "SELECT * FROM sales_order_items WHERE order_id=?", [id]
        ).fetchall()
        for item in items:
            db.execute(
                "UPDATE goods SET sold_quantity = MAX(0, sold_quantity - ?) WHERE id=?",
                [item['quantity'], item['goods_id']]
            )
    db.execute("DELETE FROM sales_orders WHERE id=?", [id])
    db.commit()
    db.close()
    flash('销售单已删除', 'success')
    return redirect(url_for('sales_list'))


@app.route('/sales/<int:id>/set-total', methods=['POST'])
def sales_set_total(id):
    """Manually override the final total for discount/makeup."""
    final_total = request.form.get('final_total', '')
    db = get_db()
    if final_total:
        db.execute("UPDATE sales_orders SET final_total=? WHERE id=?",
                   [float(final_total), id])
        flash('总价已更新', 'success')
    else:
        db.execute("UPDATE sales_orders SET final_total=NULL WHERE id=?",
                   [id])
        flash('已恢复为自动计算总价', 'success')
    db.commit()
    db.close()
    return redirect(url_for('sales_detail', id=id))




@app.route('/sales/<int:id>/update-payment', methods=['POST'])
def sales_update_payment(id):
    """Update payment status, receiver, and confirmed amount."""
    db = get_db()
    order = db.execute("SELECT * FROM sales_orders WHERE id=?", [id]).fetchone()
    if not order:
        db.close()
        flash('销售单不存在', 'danger')
        return redirect(url_for('sales_list'))
    payment_status = request.form.get('payment_status', '未付款')
    receiver = request.form.get('receiver', '').strip()
    confirmed_amount = request.form.get('confirmed_amount', '').strip()
    if not receiver:
        receiver = order.get('receiver', '') or ''
    db.execute(
        "UPDATE sales_orders SET payment_status=?, receiver=? WHERE id=?",
        [payment_status, receiver, id]
    )
    if confirmed_amount:
        db.execute(
            "UPDATE sales_orders SET confirmed_amount=? WHERE id=?",
            [float(confirmed_amount), id]
        )
    else:
        db.execute(
            "UPDATE sales_orders SET confirmed_amount=NULL WHERE id=?",
            [id]
        )
    db.commit()
    db.close()
    flash('收款信息已更新', 'success')
    return redirect(url_for('sales_detail', id=id))

@app.route("/sales/<int:id>/screenshot")
def sales_screenshot(id):
    """Render a clean printable confirmation page for screenshot."""
    db = get_db()
    order = db.execute("SELECT * FROM sales_orders WHERE id=?", [id]).fetchone()
    if not order:
        db.close()
        flash('销售单不存在', 'danger')
        return redirect(url_for('sales_list'))
    items = db.execute("""
        SELECT soi.*, g.name as goods_name, g.spec,
               c.container_no
        FROM sales_order_items soi
        JOIN goods g ON soi.goods_id=g.id
        JOIN containers c ON soi.container_id=c.id
        WHERE soi.order_id=?
        ORDER BY c.container_no, g.name
    """, [id]).fetchall()
    db.close()
    effective_total = order['final_total'] if order['final_total'] is not None else order['total_amount']
    return render_template('sales/confirm.html', order=order, items=items,
                           effective_total=effective_total)


# ─── Get goods JSON (for sales form) ──────────────────────────────────────

@app.route('/api/container/<int:cid>/goods')
def api_container_goods(cid):
    db = get_db()
    goods = db.execute(
        "SELECT id, name, spec, purchase_price, quantity, sold_quantity, (quantity - sold_quantity) as available FROM goods WHERE container_id=? AND quantity > sold_quantity ORDER BY name",
        [cid]
    ).fetchall()
    db.close()
    return jsonify([dict(g) for g in goods])


# ═══════════════════════════════════════════════════════════════════════════
#  STATISTICS
# ═══════════════════════════════════════════════════════════════════════════

@app.route('/inventory')
def inventory():
    """All products summary across all containers."""
    stock_filter = request.args.get('stock', 'all')
    container_id = request.args.get('container_id', '')
    db = get_db()
    query = """
        SELECT g.*, c.container_no, c.arrival_date, c.status as container_status
        FROM goods g
        JOIN containers c ON g.container_id = c.id
    """
    wheres = []
    if stock_filter == 'instock':
        wheres.append("g.quantity > g.sold_quantity")
    elif stock_filter == 'soldout':
        wheres.append("g.quantity <= g.sold_quantity")
    elif stock_filter == 'low':
        wheres.append("(g.quantity - g.sold_quantity) > 0 AND (g.quantity - g.sold_quantity) <= g.quantity * 0.3")
    if container_id:
        wheres.append(f"g.container_id = {int(container_id)}")
    if wheres:
        query += " WHERE " + " AND ".join(wheres)
    query += " ORDER BY c.container_no, g.name"
    goods = db.execute(query).fetchall()
    total_qty = sum(g['quantity'] for g in goods)
    total_sold = sum(g['sold_quantity'] for g in goods)
    total_cost = sum(g['purchase_price'] * g['quantity'] for g in goods)
    containers = db.execute("SELECT id, container_no FROM containers ORDER BY container_no").fetchall()
    db.close()
    return render_template('inventory.html', goods=goods,
                           total_qty=total_qty, total_sold=total_sold,
                           total_cost=total_cost, stock_filter=stock_filter,
                           containers=containers, container_id=container_id)



@app.route('/statistics/container')
def statistics_container():
    db = get_db()
    containers = db.execute("""
        SELECT c.*,
            (SELECT SUM(purchase_price * quantity) FROM goods WHERE container_id=c.id) as goods_cost,
            (SELECT COALESCE(SUM(amount),0) FROM expenses WHERE container_id=c.id) as extra_cost,
            (SELECT SUM(quantity) FROM goods WHERE container_id=c.id) as total_qty,
            (SELECT SUM(sold_quantity) FROM goods WHERE container_id=c.id) as sold_qty,
            (SELECT COALESCE(SUM(soi.subtotal),0)
             FROM sales_order_items soi
             JOIN sales_orders so ON soi.order_id=so.id
             WHERE soi.container_id=c.id AND so.status='已确认') as sales_amount
        FROM containers c
        ORDER BY c.arrival_date DESC, c.created_at DESC
    """).fetchall()
    db.close()
    return render_template('statistics/container.html',
                           containers=containers)


@app.route('/statistics/sales', methods=['GET', 'POST'])
def statistics_sales():
    db = get_db()
    partners = db.execute("SELECT * FROM partners ORDER BY name").fetchall()
    partner_groups = db.execute('''
        SELECT pg.id,
               pg.name || CASE WHEN gm_str IS NOT NULL THEN ' (' || gm_str || ')' ELSE '' END as group_name
        FROM partner_groups pg
        LEFT JOIN (SELECT group_id, GROUP_CONCAT(p.name, '、') as gm_str FROM group_members gm2 JOIN partners p ON gm2.partner_id=p.id GROUP BY group_id) gm ON gm.group_id=pg.id
        ORDER BY pg.name
    ''').fetchall()
    containers = db.execute(
        "SELECT * FROM containers ORDER BY arrival_date DESC"
    ).fetchall()

    # Build query with filters
    where_clauses = ["so.status='已确认'"]
    params = []
    date_from = request.args.get('date_from', '')
    date_to = request.args.get('date_to', '')
    group_id = request.args.get('group_id', '')
    partner_id = request.args.get('partner_id', '')
    container_id = request.args.get('container_id', '')
    goods_name = request.args.get('goods_name', '')
    partner_group_container = request.args.get('partner_group_container', '')
    customer_name = request.args.get('customer_name', '')
    payment_status = request.args.get('payment_status', '')

    if date_from:
        params.append(date_from)
    if date_to:
        where_clauses.append("so.order_date <= ?")
        params.append(date_to)
    if partner_group_container:
        where_clauses.append("soi.container_id IN (SELECT container_id FROM container_groups WHERE group_id = ?)")
        params.append(int(partner_group_container))
    elif container_id:
        where_clauses.append("soi.container_id = ?")
        params.append(int(container_id))
    if customer_name:
        where_clauses.append("so.customer_name LIKE ?")
        params.append(f"%{customer_name}%")
    if payment_status:
        where_clauses.append("so.payment_status = ?")
        params.append(payment_status)

    where_sql = " AND ".join(where_clauses) if where_clauses else "1=1"

    if partner_id:
        # filter by partner: only containers this partner is in
        partner_id = int(partner_id)
        items = db.execute(f"""
            SELECT soi.*, so.order_date, so.customer_name, so.order_no, so.payment_status,
                   g.name as goods_name, g.spec, g.purchase_price,
                   c.container_no,
                   (SELECT GROUP_CONCAT(p2.name) FROM container_groups cg2 JOIN partner_groups pg2 ON cg2.group_id=pg2.id JOIN group_members gm2 ON gm2.group_id=pg2.id JOIN partners p2 ON gm2.partner_id=p2.id WHERE cg2.container_id=c.id) as all_partners
            FROM sales_order_items soi
            JOIN sales_orders so ON soi.order_id=so.id
            JOIN goods g ON soi.goods_id=g.id
            JOIN containers c ON soi.container_id=c.id
            WHERE soi.container_id IN (
                SELECT DISTINCT cg3.container_id FROM container_groups cg3 JOIN group_members gm3 ON gm3.group_id=cg3.group_id WHERE gm3.partner_id=?
            ) AND {where_sql}
            ORDER BY so.order_date DESC, so.id DESC
        """, [partner_id] + params).fetchall()
    else:
        items = db.execute(f"""
            SELECT soi.*, so.order_date, so.customer_name, so.order_no, so.payment_status,
                   g.name as goods_name, g.spec, g.purchase_price,
                   c.container_no,
                   (SELECT GROUP_CONCAT(p2.name) FROM container_groups cg2 JOIN partner_groups pg2 ON cg2.group_id=pg2.id JOIN group_members gm2 ON gm2.group_id=pg2.id JOIN partners p2 ON gm2.partner_id=p2.id WHERE cg2.container_id=c.id) as all_partners
            FROM sales_order_items soi
            JOIN sales_orders so ON soi.order_id=so.id
            JOIN goods g ON soi.goods_id=g.id
            JOIN containers c ON soi.container_id=c.id
            WHERE {where_sql}
            ORDER BY so.order_date DESC, so.id DESC
        """, params).fetchall()

    # Apply goods name filter in Python (simple LIKE)
    if goods_name:
        items = [i for i in items if goods_name.lower() in i['goods_name'].lower()]

    total_amount = sum(i['subtotal'] for i in items)
    total_cost = sum(
        i['purchase_price'] * i['quantity'] for i in items
    )
    total_profit = total_amount - total_cost
    total_unpaid = sum(i['subtotal'] for i in items if i['payment_status'] == '未付款')

    db.close()
    return render_template('statistics/sales.html',
                           items=items, total_amount=total_amount,
                           total_cost=total_cost, total_profit=total_profit, total_unpaid=total_unpaid,
                           partners=partners, containers=containers,
                           date_from=date_from, date_to=date_to,
                           partner_id=partner_id,
                           container_id=container_id, partner_group_container=partner_group_container, partner_groups=partner_groups,
                           goods_name=goods_name,
                           customer_name=customer_name,
                           payment_status=payment_status)


@app.route('/goods/<int:id>/update-notes', methods=['POST'])
def goods_update_notes(id):
    db = get_db()
    goods = db.execute("SELECT * FROM goods WHERE id=?", [id]).fetchone()
    if not goods:
        db.close()
        flash('货物不存在', 'danger')
        return redirect(url_for('inventory'))
    notes = request.form.get('notes', '').strip()
    db.execute("UPDATE goods SET notes=? WHERE id=?", [notes, id])
    db.commit()
    db.close()
    flash('备注已更新', 'success')
    return redirect(request.referrer or url_for('inventory'))


@app.route('/goods/<int:id>/upload-image', methods=['POST'])
def goods_upload_image(id):
    db = get_db()
    goods = db.execute("SELECT * FROM goods WHERE id=?", [id]).fetchone()
    if not goods:
        db.close()
        flash('货物不存在', 'danger')
        return redirect(request.referrer or url_for('inventory'))
    image = request.files.get('image')
    if image and image.filename:
        image_path = save_upload(image)
        db.execute("UPDATE goods SET image_path=? WHERE id=?", [image_path, id])
        db.commit()
        flash('图片已上传', 'success')
    else:
        flash('请选择要上传的图片', 'warning')
    db.close()
    return redirect(request.referrer or url_for('inventory'))


@app.route('/goods/<int:id>/remove-image', methods=['POST'])
def goods_remove_image(id):
    db = get_db()
    db.execute("UPDATE goods SET image_path='' WHERE id=?", [id])
    db.commit()
    db.close()
    flash('图片已移除', 'success')
    return redirect(request.referrer or url_for('inventory'))
# ═══════════════════════════════════════════════════════════════════════════
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)


# ═══════════════════════════════════════════════════════════════════════════
#  INIT & RUN
# ═══════════════════════════════════════════════════════════════════════════

@app.before_request
def initialize():
    """Ensure DB is initialized before first request."""
    if not hasattr(app, '_db_initialized'):
        init_db()
        app._db_initialized = True
        # Ensure default 通用库存 container exists
        db = get_db()
        try:
            existing = db.execute("SELECT id FROM containers WHERE container_no='通用库存'").fetchone()
            if not existing:
                db.execute("INSERT INTO containers (container_no, arrival_date, status, notes) VALUES (?, ?, ?, ?)",
                           ['通用库存', None, '已入库', '未指定货柜的库存统一归入此处'])
                db.commit()
        except Exception:
            pass
        db.close()


@app.before_request
def check_login():
    """Require login for all routes except login/static."""
    if request.endpoint and request.endpoint not in (
        'login', 'static'
    ) and not session.get('logged_in'):
        return redirect(url_for('login', next=request.path))


if __name__ == '__main__':
    import os
    port = int(os.environ.get('PORT', 5000))
    debug = os.environ.get('FLASK_ENV', 'development') == 'development'
    init_db()
    app.run(debug=debug, host='0.0.0.0', port=port)
