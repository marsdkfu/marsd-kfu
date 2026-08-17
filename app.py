
from flask import Flask, render_template, request, redirect, url_for, session, flash, send_file
import sqlite3, os, hashlib, io
from datetime import datetime
from functools import wraps

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("DB_PATH", os.path.join(APP_DIR, "hr_decision.db"))

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-change-me")

def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con

def hash_password(p):
    return hashlib.sha256(p.encode("utf-8")).hexdigest()

def log_action(user_id, action, entity_type, entity_id, details=""):
    con = db()
    con.execute(
        "INSERT INTO audit_log(user_id, action, entity_type, entity_id, details, created_at) VALUES(?,?,?,?,?,?)",
        (user_id, action, entity_type, str(entity_id), details, datetime.now().isoformat(timespec="seconds"))
    )
    con.commit()
    con.close()

def login_required(fn):
    @wraps(fn)
    def wrapper(*a, **k):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return fn(*a, **k)
    return wrapper

def is_admin():
    return session.get("role") in ("مدير النظام","الموارد البشرية")


def role_required(*roles):
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **k):
            if "user_id" not in session:
                return redirect(url_for("login"))
            if session.get("role") not in roles:
                flash("ليس لديك صلاحية لهذا الإجراء.", "danger")
                return redirect(url_for("dashboard"))
            return fn(*a, **k)
        return wrapper
    return deco

@app.route("/healthz")
def healthz():
    try:
        con = db()
        con.execute("SELECT 1").fetchone()
        con.close()
        return {"status":"ok"}, 200
    except Exception as exc:
        return {"status":"error","detail":str(exc)}, 500

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method == "POST":
        username = request.form["username"].strip()
        password = hash_password(request.form["password"])
        con = db()
        u = con.execute("SELECT * FROM users WHERE username=? AND password_hash=? AND active=1",(username,password)).fetchone()
        con.close()
        if u:
            session["user_id"] = u["id"]
            session["name"] = u["name"]
            session["role"] = u["role"]
            session["department_id"] = u["department_id"]
            log_action(u["id"], "LOGIN", "USER", u["id"], "تسجيل دخول")
            return redirect(url_for("dashboard"))
        flash("بيانات الدخول غير صحيحة.", "danger")
    return render_template("login.html")

@app.route("/logout")
def logout():
    if session.get("user_id"):
        log_action(session["user_id"], "LOGOUT", "USER", session["user_id"], "تسجيل خروج")
    session.clear()
    return redirect(url_for("login"))


@app.route("/observations")
@login_required
def observations():
    con=db()
    status=request.args.get("status","الكل")
    rtype=request.args.get("type","الكل")
    where=["1=1"]; params=[]
    if status!="الكل":
        where.append("o.classification_status=?"); params.append(status)
    if rtype!="الكل":
        where.append("o.record_type=?"); params.append(rtype)
    rows=con.execute(f"""
      SELECT o.*,e.name employee_name,e.gender,d.name department_name,u.name creator_name,cu.name classifier_name
      FROM observations o
      LEFT JOIN employees e ON e.id=o.employee_id
      LEFT JOIN departments d ON d.id=COALESCE(o.department_id,e.department_id)
      LEFT JOIN users u ON u.id=o.created_by
      LEFT JOIN users cu ON cu.id=o.classified_by
      WHERE {' AND '.join(where)}
      ORDER BY o.created_at DESC
    """,params).fetchall()
    con.close()
    return render_template("observations.html",rows=rows,status=status,rtype=rtype)

@app.route("/observations/new",methods=["GET","POST"])
@login_required
def new_observation():
    con=db()
    employees=con.execute("SELECT e.*,d.name dept FROM employees e LEFT JOIN departments d ON d.id=e.department_id ORDER BY e.name").fetchall()
    departments=con.execute("SELECT * FROM departments ORDER BY name").fetchall()
    if request.method=="POST":
        cur=con.execute("""
          INSERT INTO observations(target_type,employee_id,department_id,title,description,source,observed_at,created_by,created_at)
          VALUES(?,?,?,?,?,?,?,?,?)
        """,(request.form["target_type"],request.form.get("employee_id") or None,request.form.get("department_id") or None,
             request.form["title"].strip(),request.form["description"].strip(),request.form.get("source","").strip(),
             request.form.get("observed_at") or None,session["user_id"],datetime.now().isoformat(timespec="seconds")))
        oid=cur.lastrowid
        con.commit(); con.close()
        log_action(session["user_id"],"CREATE","OBSERVATION",oid,request.form["title"])
        flash("تم تسجيل الملاحظة وإرسالها للتصنيف.","success")
        return redirect(url_for("observation_detail",observation_id=oid))
    con.close()
    return render_template("observation_new.html",employees=employees,departments=departments)

@app.route("/observations/<int:observation_id>")
@login_required
def observation_detail(observation_id):
    con=db()
    o=con.execute("""
      SELECT o.*,e.name employee_name,e.gender,e.job_category,d.name department_name,u.name creator_name,cu.name classifier_name
      FROM observations o
      LEFT JOIN employees e ON e.id=o.employee_id
      LEFT JOIN departments d ON d.id=COALESCE(o.department_id,e.department_id)
      LEFT JOIN users u ON u.id=o.created_by
      LEFT JOIN users cu ON cu.id=o.classified_by
      WHERE o.id=?
    """,(observation_id,)).fetchone()
    pos=None
    if o and o["record_type"]=="ميزة":
        pos=con.execute("""SELECT pr.*,pc.name category_name,pc.axis
                           FROM positive_records pr LEFT JOIN positive_categories pc ON pc.id=pr.category_id
                           WHERE pr.observation_id=?""",(observation_id,)).fetchone()
    categories=con.execute("SELECT * FROM positive_categories ORDER BY name").fetchall()
    problems=con.execute("SELECT * FROM problems ORDER BY name").fetchall()
    con.close()
    return render_template("observation_detail.html",o=o,pos=pos,categories=categories,problems=problems)

@app.post("/observations/<int:observation_id>/classify")
@role_required("مدير النظام","الموارد البشرية")
def classify_observation(observation_id):
    record_type=request.form["record_type"]
    con=db()
    o=con.execute("SELECT * FROM observations WHERE id=?",(observation_id,)).fetchone()
    if not o:
        con.close(); flash("الملاحظة غير موجودة.","danger"); return redirect(url_for("observations"))
    con.execute("""UPDATE observations SET classification_status='مصنفة',record_type=?,classified_by=?,classified_at=?,classification_note=? WHERE id=?""",
                (record_type,session["user_id"],datetime.now().isoformat(timespec="seconds"),request.form.get("classification_note",""),observation_id))
    if record_type=="مشكلة":
        problem_id=request.form.get("problem_id") or con.execute("SELECT id FROM problems ORDER BY id LIMIT 1").fetchone()["id"]
        existing=con.execute("SELECT id FROM cases WHERE description LIKE ?",(f"%[OBS-{observation_id}]%",)).fetchone()
        if not existing:
            con.execute("""INSERT INTO cases(target_type,employee_id,department_id,problem_id,priority,status,description,due_date,created_by,created_at)
                           VALUES(?,?,?,?,?,'جديدة',?,?,?,?)""",
                        (o["target_type"],o["employee_id"],o["department_id"],problem_id,request.form.get("priority","متوسطة"),
                         f"[OBS-{observation_id}] {o['description']}",request.form.get("due_date") or None,
                         session["user_id"],datetime.now().isoformat(timespec="seconds")))
    else:
        existing=con.execute("SELECT id FROM positive_records WHERE observation_id=?",(observation_id,)).fetchone()
        if not existing:
            con.execute("""INSERT INTO positive_records(observation_id,category_id,impact_level,evidence,recognition_action,generalization_status,sustainability_note,created_at)
                           VALUES(?,?,?,?,?,?,?,?)""",
                        (observation_id,request.form.get("category_id") or None,request.form.get("impact_level","متوسط"),
                         request.form.get("evidence",""),request.form.get("recognition_action",""),
                         request.form.get("generalization_status","قيد الدراسة"),request.form.get("sustainability_note",""),
                         datetime.now().isoformat(timespec="seconds")))
    con.commit(); con.close()
    log_action(session["user_id"],"CLASSIFY","OBSERVATION",observation_id,record_type)
    flash(f"تم تصنيف الملاحظة كـ «{record_type}».","success")
    return redirect(url_for("observation_detail",observation_id=observation_id))

@app.route("/positives")
@login_required
def positives():
    con=db()
    gender=request.args.get("gender","الكل"); dept=request.args.get("department","الكل"); category=request.args.get("category","الكل")
    where=["o.record_type='ميزة'"]; params=[]
    if gender!="الكل": where.append("e.gender=?"); params.append(gender)
    if dept!="الكل": where.append("d.name=?"); params.append(dept)
    if category!="الكل": where.append("pc.name=?"); params.append(category)
    rows=con.execute(f"""
      SELECT o.id observation_id,o.title,o.description,o.observed_at,o.target_type,e.name employee_name,e.gender,d.name department_name,
             pc.name category_name,pc.axis,pr.impact_level,pr.recognition_action,pr.generalization_status
      FROM observations o JOIN positive_records pr ON pr.observation_id=o.id
      LEFT JOIN positive_categories pc ON pc.id=pr.category_id
      LEFT JOIN employees e ON e.id=o.employee_id
      LEFT JOIN departments d ON d.id=COALESCE(o.department_id,e.department_id)
      WHERE {' AND '.join(where)} ORDER BY o.created_at DESC
    """,params).fetchall()
    categories=con.execute("SELECT name FROM positive_categories ORDER BY name").fetchall()
    departments=con.execute("SELECT name FROM departments ORDER BY name").fetchall()
    con.close()
    return render_template("positives.html",rows=rows,categories=categories,departments=departments,gender=gender,dept=dept,category=category)

@app.route("/excellence-dashboard")
@login_required
def excellence_dashboard():
    con=db()
    total=con.execute("SELECT COUNT(*) n FROM observations WHERE record_type='ميزة'").fetchone()["n"]
    unclassified=con.execute("SELECT COUNT(*) n FROM observations WHERE classification_status='غير مصنفة'").fetchone()["n"]
    generalizable=con.execute("SELECT COUNT(*) n FROM positive_records WHERE generalization_status IN ('موصى بالتعميم','معتمد للتعميم')").fetchone()["n"]
    top_categories=con.execute("""SELECT COALESCE(pc.name,'غير محدد') name,COUNT(*) n FROM positive_records pr
                                  LEFT JOIN positive_categories pc ON pc.id=pr.category_id GROUP BY pc.id ORDER BY n DESC LIMIT 6""").fetchall()
    top_departments=con.execute("""SELECT COALESCE(d.name,'غير محدد') name,COUNT(*) n FROM observations o
                                  LEFT JOIN employees e ON e.id=o.employee_id
                                  LEFT JOIN departments d ON d.id=COALESCE(o.department_id,e.department_id)
                                  WHERE o.record_type='ميزة' GROUP BY d.id ORDER BY n DESC LIMIT 6""").fetchall()
    con.close()
    return render_template("excellence_dashboard.html",total=total,unclassified=unclassified,generalizable=generalizable,
                           top_categories=top_categories,top_departments=top_departments)



@app.route("/executive-intelligence")
@login_required
def executive_intelligence():
    con=db()
    emp=con.execute("SELECT COUNT(*) n FROM employees").fetchone()["n"] or 1
    total_obs=con.execute("SELECT COUNT(*) n FROM observations").fetchone()["n"]
    positives=con.execute("SELECT COUNT(*) n FROM observations WHERE record_type='ميزة'").fetchone()["n"]
    problems_obs=con.execute("SELECT COUNT(*) n FROM observations WHERE record_type='مشكلة'").fetchone()["n"]
    unclassified=con.execute("SELECT COUNT(*) n FROM observations WHERE classification_status='غير مصنفة'").fetchone()["n"]
    high=con.execute("SELECT COUNT(*) n FROM cases WHERE priority='عالية' AND status NOT IN ('مغلقة','مقاسة')").fetchone()["n"]
    overdue=con.execute("SELECT COUNT(*) n FROM cases WHERE due_date IS NOT NULL AND due_date < date('now') AND status NOT IN ('مغلقة','مقاسة')").fetchone()["n"]
    generalizable=con.execute("SELECT COUNT(*) n FROM positive_records WHERE generalization_status IN ('موصى بالتعميم','معتمد للتعميم')").fetchone()["n"]
    pending_decisions=con.execute("SELECT COUNT(*) n FROM decisions WHERE status NOT IN ('مغلق','مقاس')").fetchone()["n"]
    depts=con.execute("""
      SELECT d.id,d.name,COUNT(DISTINCT e.id) employees,
       SUM(CASE WHEN o.record_type='ميزة' THEN 1 ELSE 0 END) positives,
       SUM(CASE WHEN o.record_type='مشكلة' THEN 1 ELSE 0 END) problems,
       SUM(CASE WHEN c.priority='عالية' AND c.status NOT IN ('مغلقة','مقاسة') THEN 1 ELSE 0 END) high_cases
      FROM departments d
      LEFT JOIN employees e ON e.department_id=d.id
      LEFT JOIN observations o ON COALESCE(o.department_id,e.department_id)=d.id
      LEFT JOIN cases c ON COALESCE(c.department_id,e.department_id)=d.id
      GROUP BY d.id ORDER BY problems DESC
    """).fetchall()
    con.close()
    pulse={"employees":emp,"observations":total_obs,"positives":positives,"problems":problems_obs,
           "unclassified":unclassified,"high":high,"overdue":overdue,"generalizable":generalizable,
           "pending_decisions":pending_decisions}
    return render_template("executive_intelligence.html",pulse=pulse,depts=depts)

@app.route("/early-warning")
@login_required
def early_warning():
    con=db()
    warnings=[]
    rows=con.execute("""SELECT p.name,COUNT(*) n FROM cases c JOIN problems p ON p.id=c.problem_id
                        WHERE c.status NOT IN ('مغلقة','مقاسة') GROUP BY p.id HAVING COUNT(*)>=2 ORDER BY n DESC""").fetchall()
    for r in rows:
        warnings.append({"level":"متوسط","title":"تكرار مشكلة","detail":f"{r['name']} تكررت في {r['n']} حالات مفتوحة"})
    n=con.execute("SELECT COUNT(*) n FROM observations WHERE classification_status='غير مصنفة'").fetchone()["n"]
    if n: warnings.append({"level":"متوسط","title":"ملاحظات تنتظر التصنيف","detail":f"يوجد {n} ملاحظات تحتاج مراجعة الأدمن"})
    n=con.execute("SELECT COUNT(*) n FROM cases WHERE priority='عالية' AND status NOT IN ('مغلقة','مقاسة')").fetchone()["n"]
    if n: warnings.append({"level":"عالي","title":"حالات عالية الأولوية","detail":f"يوجد {n} حالات عالية الأولوية تحتاج تدخلًا"})
    n=con.execute("SELECT COUNT(*) n FROM cases WHERE due_date IS NOT NULL AND due_date < date('now') AND status NOT IN ('مغلقة','مقاسة')").fetchone()["n"]
    if n: warnings.append({"level":"عالي","title":"حالات متأخرة","detail":f"يوجد {n} حالات تجاوزت تاريخ الاستحقاق"})
    con.close()
    return render_template("early_warning.html",warnings=warnings)

@app.route("/recommendations")
@login_required
def recommendations():
    con=db()
    rows=con.execute("""
      SELECT p.id,p.name,COUNT(c.id) cases_count,
             GROUP_CONCAT(DISTINCT s.name) solutions
      FROM problems p
      LEFT JOIN cases c ON c.problem_id=p.id
      LEFT JOIN case_solutions cs ON cs.case_id=c.id
      LEFT JOIN solutions s ON s.id=cs.solution_id
      GROUP BY p.id ORDER BY cases_count DESC
    """).fetchall()
    positives=con.execute("""SELECT pc.name,COUNT(*) n
      FROM positive_records pr LEFT JOIN positive_categories pc ON pc.id=pr.category_id
      WHERE pr.generalization_status IN ('موصى بالتعميم','معتمد للتعميم')
      GROUP BY pc.id ORDER BY n DESC""").fetchall()
    con.close()
    return render_template("recommendations.html",rows=rows,positives=positives)

@app.route("/decisions",methods=["GET","POST"])
@role_required("مدير النظام","الموارد البشرية")
def decisions():
    con=db()
    if request.method=="POST":
        con.execute("""INSERT INTO decisions(title,scope_type,department_id,problem_id,description,owner,
          baseline_value,target_value,metric_name,estimated_cost,start_date,review_date,status,created_by,created_at)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",(
          request.form["title"],request.form.get("scope_type"),request.form.get("department_id") or None,
          request.form.get("problem_id") or None,request.form.get("description"),request.form.get("owner"),
          request.form.get("baseline_value") or None,request.form.get("target_value") or None,
          request.form.get("metric_name"),request.form.get("estimated_cost") or 0,
          request.form.get("start_date") or None,request.form.get("review_date") or None,
          "قيد الدراسة",session["user_id"],datetime.now().isoformat(timespec="seconds")))
        con.commit()
        flash("تم إنشاء قرار للمتابعة وقياس الأثر.","success")
    rows=con.execute("""SELECT de.*,d.name department_name,p.name problem_name FROM decisions de
      LEFT JOIN departments d ON d.id=de.department_id LEFT JOIN problems p ON p.id=de.problem_id
      ORDER BY de.created_at DESC""").fetchall()
    departments=con.execute("SELECT * FROM departments ORDER BY name").fetchall()
    problems=con.execute("SELECT * FROM problems ORDER BY name").fetchall()
    con.close()
    return render_template("decisions_v4.html",rows=rows,departments=departments,problems=problems)

@app.route("/decisions/<int:decision_id>/scenarios",methods=["GET","POST"])
@role_required("مدير النظام","الموارد البشرية")
def decision_scenarios(decision_id):
    con=db()
    if request.method=="POST":
        con.execute("""INSERT INTO decision_scenarios(decision_id,name,intervention_type,estimated_cost,expected_impact,expected_days,risk_level,notes)
                       VALUES(?,?,?,?,?,?,?,?)""",(decision_id,request.form["name"],request.form.get("intervention_type"),
                       request.form.get("estimated_cost") or 0,request.form.get("expected_impact") or None,
                       request.form.get("expected_days") or None,request.form.get("risk_level"),request.form.get("notes")))
        con.commit()
    decision=con.execute("SELECT * FROM decisions WHERE id=?",(decision_id,)).fetchone()
    rows=con.execute("SELECT * FROM decision_scenarios WHERE decision_id=? ORDER BY expected_impact DESC",(decision_id,)).fetchall()
    con.close()
    return render_template("scenarios.html",decision=decision,rows=rows)

@app.route("/data-quality")
@role_required("مدير النظام","الموارد البشرية")
def data_quality():
    con=db()
    checks=[
      ("ملاحظات غير مصنفة",con.execute("SELECT COUNT(*) n FROM observations WHERE classification_status='غير مصنفة'").fetchone()["n"],"تحتاج مراجعة وتصنيف"),
      ("حالات بلا تاريخ استحقاق",con.execute("SELECT COUNT(*) n FROM cases WHERE due_date IS NULL AND status NOT IN ('مغلقة','مقاسة')").fetchone()["n"],"أضف موعد متابعة"),
      ("قرارات بلا مؤشر قياس",con.execute("SELECT COUNT(*) n FROM decisions WHERE metric_name IS NULL OR trim(metric_name)=''").fetchone()["n"],"حدد مؤشرًا قبل التنفيذ"),
      ("قرارات بلا قيمة مستهدفة",con.execute("SELECT COUNT(*) n FROM decisions WHERE target_value IS NULL").fetchone()["n"],"حدد القيمة المستهدفة"),
      ("مزايا بلا فئة",con.execute("SELECT COUNT(*) n FROM positive_records WHERE category_id IS NULL").fetchone()["n"],"استكمل تصنيف الميزة")
    ]
    con.close()
    return render_template("data_quality.html",checks=checks)

@app.route("/knowledge")
@login_required
def knowledge():
    con=db()
    positives=con.execute("""SELECT o.title,o.description,pc.name category,pr.impact_level,pr.generalization_status,d.name department
      FROM observations o JOIN positive_records pr ON pr.observation_id=o.id
      LEFT JOIN positive_categories pc ON pc.id=pr.category_id
      LEFT JOIN employees e ON e.id=o.employee_id LEFT JOIN departments d ON d.id=COALESCE(o.department_id,e.department_id)
      WHERE pr.generalization_status IN ('موصى بالتعميم','معتمد للتعميم') ORDER BY o.created_at DESC""").fetchall()
    problems=con.execute("""SELECT p.name problem,s.name solution,COUNT(*) uses
      FROM case_solutions cs JOIN cases c ON c.id=cs.case_id JOIN problems p ON p.id=c.problem_id JOIN solutions s ON s.id=cs.solution_id
      GROUP BY p.id,s.id ORDER BY uses DESC""").fetchall()
    con.close()
    return render_template("knowledge.html",positives=positives,problems=problems)


@app.route("/department-360/<int:department_id>")
@login_required
def department_360(department_id):
    con=db()
    d=con.execute("SELECT * FROM departments WHERE id=?",(department_id,)).fetchone()
    employees=con.execute("SELECT COUNT(*) n FROM employees WHERE department_id=?",(department_id,)).fetchone()["n"]
    positives=con.execute("""SELECT COUNT(*) n FROM observations o LEFT JOIN employees e ON e.id=o.employee_id
        WHERE COALESCE(o.department_id,e.department_id)=? AND o.record_type='ميزة'""",(department_id,)).fetchone()["n"]
    problems=con.execute("""SELECT COUNT(*) n FROM observations o LEFT JOIN employees e ON e.id=o.employee_id
        WHERE COALESCE(o.department_id,e.department_id)=? AND o.record_type='مشكلة'""",(department_id,)).fetchone()["n"]
    open_cases=con.execute("""SELECT COUNT(*) n FROM cases c LEFT JOIN employees e ON e.id=c.employee_id
        WHERE COALESCE(c.department_id,e.department_id)=? AND c.status NOT IN ('مغلقة','مقاسة')""",(department_id,)).fetchone()["n"]
    high=con.execute("""SELECT COUNT(*) n FROM cases c LEFT JOIN employees e ON e.id=c.employee_id
        WHERE COALESCE(c.department_id,e.department_id)=? AND c.priority='عالية' AND c.status NOT IN ('مغلقة','مقاسة')""",(department_id,)).fetchone()["n"]
    decisions_count=con.execute("SELECT COUNT(*) n FROM decisions WHERE department_id=?",(department_id,)).fetchone()["n"]
    top_problems=con.execute("""SELECT p.name,COUNT(*) n FROM cases c JOIN problems p ON p.id=c.problem_id
        LEFT JOIN employees e ON e.id=c.employee_id WHERE COALESCE(c.department_id,e.department_id)=?
        GROUP BY p.id ORDER BY n DESC LIMIT 5""",(department_id,)).fetchall()
    top_pos=con.execute("""SELECT pc.name,COUNT(*) n FROM observations o JOIN positive_records pr ON pr.observation_id=o.id
        LEFT JOIN positive_categories pc ON pc.id=pr.category_id LEFT JOIN employees e ON e.id=o.employee_id
        WHERE COALESCE(o.department_id,e.department_id)=? GROUP BY pc.id ORDER BY n DESC LIMIT 5""",(department_id,)).fetchall()
    # KAFU index: balanced organizational indicator, not an individual performance rating.
    denom=max(1,positives+problems)
    positive_ratio=positives/denom
    burden=min(1,(open_cases+high*2)/max(1,employees))
    kafu=max(0,min(100,round(60*positive_ratio + 40*(1-burden))))
    trend="متميز" if kafu>=80 else ("إيجابي" if kafu>=65 else ("مستقر" if kafu>=50 else "يحتاج متابعة"))
    con.close()
    return render_template("department_360.html",d=d,employees=employees,positives=positives,problems=problems,
      open_cases=open_cases,high=high,decisions_count=decisions_count,top_problems=top_problems,top_pos=top_pos,kafu=kafu,trend=trend)


@app.route("/employees")
@login_required
def employees_directory():
    con=db()
    rows=con.execute("""SELECT e.*,d.name department_name,CASE
 WHEN e.birth_date IS NULL OR trim(e.birth_date)='' THEN NULL
 ELSE CAST(strftime('%Y','now') AS INTEGER)-CAST(strftime('%Y',e.birth_date) AS INTEGER)
      - (strftime('%m-%d','now') < strftime('%m-%d',e.birth_date))
 END AS age
                        FROM employees e LEFT JOIN departments d ON d.id=e.department_id
                        ORDER BY e.name""").fetchall()
    con.close()
    return render_template("employees.html",rows=rows)

@app.route("/employees/<int:employee_id>/edit",methods=["GET","POST"])
@role_required("مدير النظام","الموارد البشرية")
def edit_employee(employee_id):
    con=db()
    if request.method=="POST":
        con.execute("""UPDATE employees SET name=?,department_id=?,gender=?,nationality=?,birth_date=?,
                       job_category=?,job_title=? WHERE id=?""",
                    (request.form["name"],request.form.get("department_id") or None,request.form.get("gender"),
                     request.form.get("nationality"),request.form.get("birth_date") or None,
                     request.form.get("job_category"),request.form.get("job_title"),employee_id))
        con.commit(); con.close()
        log_action(session["user_id"],"UPDATE","EMPLOYEE",employee_id,"تحديث بيانات وتصنيفات الموظف")
        flash("تم تحديث بيانات الموظف والعمر سيُحتسب تلقائيًا من تاريخ الميلاد.","success")
        return redirect(url_for("employee_360",employee_id=employee_id))
    e=con.execute(f"""SELECT e.*,d.name department_name,CASE
 WHEN e.birth_date IS NULL OR trim(e.birth_date)='' THEN NULL
 ELSE CAST(strftime('%Y','now') AS INTEGER)-CAST(strftime('%Y',e.birth_date) AS INTEGER)
      - (strftime('%m-%d','now') < strftime('%m-%d',e.birth_date))
 END AS age
                      FROM employees e LEFT JOIN departments d ON d.id=e.department_id WHERE e.id=?""",(employee_id,)).fetchone()
    departments=con.execute("SELECT * FROM departments ORDER BY name").fetchall()
    con.close()
    return render_template("employee_edit.html",e=e,departments=departments)

@app.route("/report-builder")
@login_required
def report_builder():
    con=db()
    filters={
      "department":request.args.get("department","الكل"),
      "gender":request.args.get("gender","الكل"),
      "nationality":request.args.get("nationality","الكل"),
      "job_category":request.args.get("job_category","الكل"),
      "record_type":request.args.get("record_type","الكل"),
      "problem":request.args.get("problem","الكل"),
      "positive_category":request.args.get("positive_category","الكل"),
      "status":request.args.get("status","الكل"),
      "age_min":request.args.get("age_min",""),
      "age_max":request.args.get("age_max",""),
      "date_from":request.args.get("date_from",""),
      "date_to":request.args.get("date_to","")
    }

    obs_where=["1=1"]; obs_params=[]
    if filters["department"]!="الكل": obs_where.append("d.name=?"); obs_params.append(filters["department"])
    if filters["gender"]!="الكل": obs_where.append("e.gender=?"); obs_params.append(filters["gender"])
    if filters["nationality"]!="الكل": obs_where.append("e.nationality=?"); obs_params.append(filters["nationality"])
    if filters["job_category"]!="الكل": obs_where.append("e.job_category=?"); obs_params.append(filters["job_category"])
    if filters["record_type"]!="الكل": obs_where.append("o.record_type=?"); obs_params.append(filters["record_type"])
    if filters["positive_category"]!="الكل": obs_where.append("pc.name=?"); obs_params.append(filters["positive_category"])
    if filters["age_min"]: obs_where.append("(CASE WHEN e.birth_date IS NULL OR trim(e.birth_date)='' THEN NULL ELSE CAST(strftime('%Y','now') AS INTEGER)-CAST(strftime('%Y',e.birth_date) AS INTEGER)-(strftime('%m-%d','now') < strftime('%m-%d',e.birth_date)) END)>=?"); obs_params.append(int(filters["age_min"]))
    if filters["age_max"]: obs_where.append("(CASE WHEN e.birth_date IS NULL OR trim(e.birth_date)='' THEN NULL ELSE CAST(strftime('%Y','now') AS INTEGER)-CAST(strftime('%Y',e.birth_date) AS INTEGER)-(strftime('%m-%d','now') < strftime('%m-%d',e.birth_date)) END)<=?"); obs_params.append(int(filters["age_max"]))
    if filters["date_from"]: obs_where.append("date(COALESCE(o.observed_at,substr(o.created_at,1,10)))>=date(?)"); obs_params.append(filters["date_from"])
    if filters["date_to"]: obs_where.append("date(COALESCE(o.observed_at,substr(o.created_at,1,10)))<=date(?)"); obs_params.append(filters["date_to"])

    observations=con.execute(f"""SELECT o.id,o.title,o.record_type,o.classification_status,o.observed_at,
      e.id employee_id,e.name employee_name,e.gender,e.nationality,e.birth_date,CASE
 WHEN e.birth_date IS NULL OR trim(e.birth_date)='' THEN NULL
 ELSE CAST(strftime('%Y','now') AS INTEGER)-CAST(strftime('%Y',e.birth_date) AS INTEGER)
      - (strftime('%m-%d','now') < strftime('%m-%d',e.birth_date))
 END AS age,e.job_category,
      d.name department_name,pc.name positive_category
      FROM observations o
      LEFT JOIN employees e ON e.id=o.employee_id
      LEFT JOIN departments d ON d.id=COALESCE(o.department_id,e.department_id)
      LEFT JOIN positive_records pr ON pr.observation_id=o.id
      LEFT JOIN positive_categories pc ON pc.id=pr.category_id
      WHERE {' AND '.join(obs_where)} ORDER BY o.created_at DESC""",obs_params).fetchall()

    case_where=["1=1"]; case_params=[]
    if filters["department"]!="الكل": case_where.append("d.name=?"); case_params.append(filters["department"])
    if filters["gender"]!="الكل": case_where.append("e.gender=?"); case_params.append(filters["gender"])
    if filters["nationality"]!="الكل": case_where.append("e.nationality=?"); case_params.append(filters["nationality"])
    if filters["job_category"]!="الكل": case_where.append("e.job_category=?"); case_params.append(filters["job_category"])
    if filters["problem"]!="الكل": case_where.append("p.name=?"); case_params.append(filters["problem"])
    if filters["status"]!="الكل": case_where.append("c.status=?"); case_params.append(filters["status"])
    if filters["age_min"]: case_where.append("(CASE WHEN e.birth_date IS NULL OR trim(e.birth_date)='' THEN NULL ELSE CAST(strftime('%Y','now') AS INTEGER)-CAST(strftime('%Y',e.birth_date) AS INTEGER)-(strftime('%m-%d','now') < strftime('%m-%d',e.birth_date)) END)>=?"); case_params.append(int(filters["age_min"]))
    if filters["age_max"]: case_where.append("(CASE WHEN e.birth_date IS NULL OR trim(e.birth_date)='' THEN NULL ELSE CAST(strftime('%Y','now') AS INTEGER)-CAST(strftime('%Y',e.birth_date) AS INTEGER)-(strftime('%m-%d','now') < strftime('%m-%d',e.birth_date)) END)<=?"); case_params.append(int(filters["age_max"]))
    if filters["date_from"]: case_where.append("date(substr(c.created_at,1,10))>=date(?)"); case_params.append(filters["date_from"])
    if filters["date_to"]: case_where.append("date(substr(c.created_at,1,10))<=date(?)"); case_params.append(filters["date_to"])

    cases=con.execute(f"""SELECT c.id,c.priority,c.status,c.created_at,
      e.id employee_id,e.name employee_name,e.gender,e.nationality,e.birth_date,CASE
 WHEN e.birth_date IS NULL OR trim(e.birth_date)='' THEN NULL
 ELSE CAST(strftime('%Y','now') AS INTEGER)-CAST(strftime('%Y',e.birth_date) AS INTEGER)
      - (strftime('%m-%d','now') < strftime('%m-%d',e.birth_date))
 END AS age,e.job_category,
      d.name department_name,p.name problem_name
      FROM cases c LEFT JOIN employees e ON e.id=c.employee_id
      LEFT JOIN departments d ON d.id=COALESCE(c.department_id,e.department_id)
      JOIN problems p ON p.id=c.problem_id
      WHERE {' AND '.join(case_where)} ORDER BY c.created_at DESC""",case_params).fetchall()

    departments=con.execute("SELECT name FROM departments ORDER BY name").fetchall()
    nationalities=con.execute("SELECT DISTINCT nationality FROM employees WHERE nationality IS NOT NULL AND trim(nationality)<>'' ORDER BY nationality").fetchall()
    job_categories=con.execute("SELECT DISTINCT job_category FROM employees WHERE job_category IS NOT NULL AND trim(job_category)<>'' ORDER BY job_category").fetchall()
    problems=con.execute("SELECT name FROM problems ORDER BY name").fetchall()
    positive_categories=con.execute("SELECT name FROM positive_categories ORDER BY name").fetchall()
    statuses=con.execute("SELECT DISTINCT status FROM cases ORDER BY status").fetchall()
    con.close()
    summary={
      "observations":len(observations),"cases":len(cases),
      "positives":sum(1 for r in observations if r["record_type"]=="ميزة"),
      "problems":sum(1 for r in observations if r["record_type"]=="مشكلة"),
      "high":sum(1 for r in cases if r["priority"]=="عالية")
    }
    return render_template("report_builder.html",observations=observations,cases=cases,filters=filters,summary=summary,
      departments=departments,nationalities=nationalities,job_categories=job_categories,problems=problems,
      positive_categories=positive_categories,statuses=statuses)

@app.route("/employee-360/<int:employee_id>")
@login_required
def employee_360(employee_id):
    con=db()
    e=con.execute("""SELECT e.*,d.name department_name,CASE
 WHEN e.birth_date IS NULL OR trim(e.birth_date)='' THEN NULL
 ELSE CAST(strftime('%Y','now') AS INTEGER)-CAST(strftime('%Y',e.birth_date) AS INTEGER)
      - (strftime('%m-%d','now') < strftime('%m-%d',e.birth_date))
 END AS age FROM employees e LEFT JOIN departments d ON d.id=e.department_id WHERE e.id=?""",(employee_id,)).fetchone()
    positives=con.execute("SELECT COUNT(*) n FROM observations WHERE employee_id=? AND record_type='ميزة'",(employee_id,)).fetchone()["n"]
    problems=con.execute("SELECT COUNT(*) n FROM observations WHERE employee_id=? AND record_type='مشكلة'",(employee_id,)).fetchone()["n"]
    cases=con.execute("""SELECT c.*,p.name problem_name FROM cases c LEFT JOIN problems p ON p.id=c.problem_id
                         WHERE c.employee_id=? ORDER BY c.created_at DESC LIMIT 10""",(employee_id,)).fetchall()
    pos=con.execute("""SELECT o.title,pc.name category,pr.impact_level,pr.generalization_status
      FROM observations o JOIN positive_records pr ON pr.observation_id=o.id LEFT JOIN positive_categories pc ON pc.id=pr.category_id
      WHERE o.employee_id=? ORDER BY o.created_at DESC LIMIT 10""",(employee_id,)).fetchall()
    con.close()
    return render_template("employee_360.html",e=e,positives=positives,problems=problems,cases=cases,pos=pos)

@app.route("/kafu-index")
@login_required
def kafu_index():
    con=db()
    departments=con.execute("SELECT * FROM departments ORDER BY name").fetchall()
    rows=[]
    for d in departments:
        emp=con.execute("SELECT COUNT(*) n FROM employees WHERE department_id=?",(d["id"],)).fetchone()["n"]
        pos=con.execute("""SELECT COUNT(*) n FROM observations o LEFT JOIN employees e ON e.id=o.employee_id
            WHERE COALESCE(o.department_id,e.department_id)=? AND o.record_type='ميزة'""",(d["id"],)).fetchone()["n"]
        prob=con.execute("""SELECT COUNT(*) n FROM observations o LEFT JOIN employees e ON e.id=o.employee_id
            WHERE COALESCE(o.department_id,e.department_id)=? AND o.record_type='مشكلة'""",(d["id"],)).fetchone()["n"]
        opened=con.execute("""SELECT COUNT(*) n FROM cases c LEFT JOIN employees e ON e.id=c.employee_id
            WHERE COALESCE(c.department_id,e.department_id)=? AND c.status NOT IN ('مغلقة','مقاسة')""",(d["id"],)).fetchone()["n"]
        high=con.execute("""SELECT COUNT(*) n FROM cases c LEFT JOIN employees e ON e.id=c.employee_id
            WHERE COALESCE(c.department_id,e.department_id)=? AND c.priority='عالية' AND c.status NOT IN ('مغلقة','مقاسة')""",(d["id"],)).fetchone()["n"]
        denom=max(1,pos+prob); positive_ratio=pos/denom; burden=min(1,(opened+high*2)/max(1,emp))
        score=max(0,min(100,round(60*positive_ratio+40*(1-burden))))
        status="متميز" if score>=80 else ("إيجابي" if score>=65 else ("مستقر" if score>=50 else "يحتاج متابعة"))
        rows.append({"id":d["id"],"name":d["name"],"employees":emp,"positives":pos,"problems":prob,"open":opened,"score":score,"status":status})
    rows.sort(key=lambda x:x["score"],reverse=True)
    con.close()
    return render_template("kafu_index.html",rows=rows)

@app.route("/executive-brief")
@login_required
def executive_brief():
    con=db()
    total=con.execute("SELECT COUNT(*) n FROM observations").fetchone()["n"]
    positives=con.execute("SELECT COUNT(*) n FROM observations WHERE record_type='ميزة'").fetchone()["n"]
    problems=con.execute("SELECT COUNT(*) n FROM observations WHERE record_type='مشكلة'").fetchone()["n"]
    unclassified=con.execute("SELECT COUNT(*) n FROM observations WHERE classification_status='غير مصنفة'").fetchone()["n"]
    high=con.execute("SELECT COUNT(*) n FROM cases WHERE priority='عالية' AND status NOT IN ('مغلقة','مقاسة')").fetchone()["n"]
    overdue=con.execute("SELECT COUNT(*) n FROM cases WHERE due_date IS NOT NULL AND due_date < date('now') AND status NOT IN ('مغلقة','مقاسة')").fetchone()["n"]
    generalizable=con.execute("SELECT COUNT(*) n FROM positive_records WHERE generalization_status IN ('موصى بالتعميم','معتمد للتعميم')").fetchone()["n"]
    decisions_open=con.execute("SELECT COUNT(*) n FROM decisions WHERE status NOT IN ('مغلق','مقاس')").fetchone()["n"]
    top_problem=con.execute("""SELECT p.name,COUNT(*) n FROM cases c JOIN problems p ON p.id=c.problem_id GROUP BY p.id ORDER BY n DESC LIMIT 1""").fetchone()
    top_positive=con.execute("""SELECT pc.name,COUNT(*) n FROM positive_records pr LEFT JOIN positive_categories pc ON pc.id=pr.category_id
                                GROUP BY pc.id ORDER BY n DESC LIMIT 1""").fetchone()
    con.close()
    sentences=[]
    sentences.append(f"يحتوي المرصد على {total} ملاحظة مصنفة وغير مصنفة؛ منها {positives} ميزة و{problems} مشكلة.")
    if unclassified: sentences.append(f"هناك {unclassified} ملاحظات تنتظر تصنيف الأدمن.")
    if high: sentences.append(f"توجد {high} حالات عالية الأولوية تستحق المتابعة التنفيذية.")
    if overdue: sentences.append(f"هناك {overdue} حالات تجاوزت تاريخ الاستحقاق.")
    if generalizable: sentences.append(f"تم رصد {generalizable} ممارسات إيجابية مرشحة أو معتمدة للتعميم.")
    if decisions_open: sentences.append(f"يوجد {decisions_open} قرار قيد الدراسة أو المتابعة وقياس الأثر.")
    if top_problem: sentences.append(f"أكثر مشكلة ظهورًا حاليًا: {top_problem['name']}.")
    if top_positive: sentences.append(f"أبرز مجال إيجابي مرصود: {top_positive['name']}.")
    return render_template("executive_brief.html",sentences=sentences)

@app.route("/trend-analysis")
@login_required
def trend_analysis():
    con=db()
    monthly=con.execute("""SELECT substr(created_at,1,7) month,
      SUM(CASE WHEN record_type='ميزة' THEN 1 ELSE 0 END) positives,
      SUM(CASE WHEN record_type='مشكلة' THEN 1 ELSE 0 END) problems,
      COUNT(*) total
      FROM observations GROUP BY substr(created_at,1,7) ORDER BY month DESC LIMIT 12""").fetchall()
    cases=con.execute("""SELECT substr(created_at,1,7) month,COUNT(*) total,
      SUM(CASE WHEN priority='عالية' THEN 1 ELSE 0 END) high
      FROM cases GROUP BY substr(created_at,1,7) ORDER BY month DESC LIMIT 12""").fetchall()
    con.close()
    return render_template("trend_analysis.html",monthly=monthly,cases=cases)


@app.route("/pilot")
@login_required
def pilot():
    con=db()
    counts={
      "employees":con.execute("SELECT COUNT(*) n FROM employees").fetchone()["n"],
      "observations":con.execute("SELECT COUNT(*) n FROM observations").fetchone()["n"],
      "positives":con.execute("SELECT COUNT(*) n FROM observations WHERE record_type='ميزة'").fetchone()["n"],
      "problems":con.execute("SELECT COUNT(*) n FROM observations WHERE record_type='مشكلة'").fetchone()["n"],
      "unclassified":con.execute("SELECT COUNT(*) n FROM observations WHERE classification_status='غير مصنفة'").fetchone()["n"],
      "cases":con.execute("SELECT COUNT(*) n FROM cases").fetchone()["n"],
      "decisions":con.execute("SELECT COUNT(*) n FROM decisions").fetchone()["n"],
      "scenarios":con.execute("SELECT COUNT(*) n FROM decision_scenarios").fetchone()["n"]
    }
    con.close()
    return render_template("pilot.html",counts=counts)

@app.route("/")
@login_required
def dashboard():
    con = db()
    observations_total = con.execute("SELECT COUNT(*) n FROM observations").fetchone()["n"]
    unclassified = con.execute("SELECT COUNT(*) n FROM observations WHERE classification_status='غير مصنفة'").fetchone()["n"]
    positives_total = con.execute("SELECT COUNT(*) n FROM observations WHERE record_type='ميزة'").fetchone()["n"]
    total = con.execute("SELECT COUNT(*) n FROM cases").fetchone()["n"]
    open_cases = con.execute("SELECT COUNT(*) n FROM cases WHERE status NOT IN ('مغلقة')").fetchone()["n"]
    high = con.execute("SELECT COUNT(*) n FROM cases WHERE priority='عالية' AND status<>'مغلقة'").fetchone()["n"]
    overdue = con.execute("SELECT COUNT(*) n FROM cases WHERE due_date IS NOT NULL AND due_date < date('now') AND status<>'مغلقة'").fetchone()["n"]
    pending_decisions = con.execute("SELECT COUNT(*) n FROM decisions WHERE status='بانتظار الاعتماد'").fetchone()["n"]
    top_problems = con.execute("""
        SELECT p.name, COUNT(*) n
        FROM cases c JOIN problems p ON p.id=c.problem_id
        GROUP BY p.id ORDER BY n DESC LIMIT 5
    """).fetchall()
    dept_health = con.execute("""
        SELECT d.name,
               COUNT(c.id) cases_count,
               SUM(CASE WHEN c.priority='عالية' AND c.status<>'مغلقة' THEN 1 ELSE 0 END) high_count,
               MAX(0,100 - SUM(CASE WHEN c.priority='عالية' AND c.status<>'مغلقة' THEN 15 ELSE 0 END)
                        - SUM(CASE WHEN c.status<>'مغلقة' THEN 8 ELSE 0 END)) health
        FROM departments d
        LEFT JOIN employees e ON e.department_id=d.id
        LEFT JOIN cases c ON c.employee_id=e.id
        GROUP BY d.id ORDER BY health ASC
    """).fetchall()
    alerts = con.execute("SELECT * FROM alerts ORDER BY created_at DESC LIMIT 6").fetchall()
    con.close()
    return render_template("dashboard.html", total=total, open_cases=open_cases, high=high, observations_total=observations_total, unclassified=unclassified, positives_total=positives_total,
                           overdue=overdue, pending_decisions=pending_decisions,
                           top_problems=top_problems, dept_health=dept_health, alerts=alerts)

@app.route("/cases")
@login_required
def cases():
    con = db()
    rows = con.execute("""
      SELECT c.*, e.name employee_name, d.name department_name, p.name problem_name
      FROM cases c
      LEFT JOIN employees e ON e.id=c.employee_id
      LEFT JOIN departments d ON d.id=COALESCE(c.department_id,e.department_id)
      JOIN problems p ON p.id=c.problem_id
      ORDER BY c.created_at DESC
    """).fetchall()
    con.close()
    return render_template("cases.html", rows=rows)

@app.route("/cases/new", methods=["GET","POST"])
@role_required("مدير النظام","الموارد البشرية","مدير إدارة","محلل")
def new_case():
    con = db()
    employees = con.execute("SELECT e.*,d.name dept FROM employees e LEFT JOIN departments d ON d.id=e.department_id ORDER BY e.name").fetchall()
    departments = con.execute("SELECT * FROM departments ORDER BY name").fetchall()
    problems = con.execute("SELECT * FROM problems ORDER BY name").fetchall()
    if request.method == "POST":
        target_type = request.form["target_type"]
        employee_id = request.form.get("employee_id") or None
        department_id = request.form.get("department_id") or None
        problem_id = request.form["problem_id"]
        priority = request.form["priority"]
        description = request.form["description"]
        due_date = request.form.get("due_date") or None
        cur = con.execute("""
          INSERT INTO cases(target_type,employee_id,department_id,problem_id,priority,status,description,due_date,created_by,created_at)
          VALUES(?,?,?,?,?,'جديدة',?,?,?,?,?)
        """.replace("?,?,?,?,?,'جديدة',?,?,?,?,?","?,?,?,?,?,'جديدة',?,?,?,?"),
        (target_type, employee_id, department_id, problem_id, priority, description, due_date, session["user_id"], datetime.now().isoformat(timespec="seconds")))
        case_id = cur.lastrowid
        con.execute("INSERT INTO case_timeline(case_id,event,details,created_by,created_at) VALUES(?,?,?,?,?)",
                    (case_id,"تم تسجيل الحالة","تم إنشاء الحالة",session["user_id"],datetime.now().isoformat(timespec="seconds")))
        con.commit()
        con.close()
        log_action(session["user_id"],"CREATE","CASE",case_id,description[:120])
        return redirect(url_for("case_detail",case_id=case_id))
    con.close()
    return render_template("case_new.html",employees=employees,departments=departments,problems=problems)

@app.route("/cases/<int:case_id>")
@login_required
def case_detail(case_id):
    con=db()
    c=con.execute("""
      SELECT c.*,e.name employee_name,e.gender,e.job_category,d.name department_name,p.name problem_name,p.axis
      FROM cases c
      LEFT JOIN employees e ON e.id=c.employee_id
      LEFT JOIN departments d ON d.id=COALESCE(c.department_id,e.department_id)
      JOIN problems p ON p.id=c.problem_id
      WHERE c.id=?
    """,(case_id,)).fetchone()
    timeline=con.execute("""
      SELECT t.*,u.name user_name FROM case_timeline t LEFT JOIN users u ON u.id=t.created_by
      WHERE case_id=? ORDER BY created_at DESC
    """,(case_id,)).fetchall()
    causes=con.execute("SELECT * FROM root_causes WHERE case_id=?",(case_id,)).fetchall()
    solutions=con.execute("""
      SELECT cs.*,s.name solution_name FROM case_solutions cs JOIN solutions s ON s.id=cs.solution_id WHERE cs.case_id=?
    """,(case_id,)).fetchall()
    tasks=con.execute("""
      SELECT t.*,u.name owner_name FROM tasks t LEFT JOIN users u ON u.id=t.owner_user_id WHERE t.case_id=? ORDER BY due_date
    """,(case_id,)).fetchall()
    decisions=con.execute("SELECT * FROM decisions WHERE case_id=? ORDER BY created_at DESC",(case_id,)).fetchall()
    all_solutions=con.execute("SELECT * FROM solutions ORDER BY name").fetchall()
    users=con.execute("SELECT * FROM users WHERE active=1 ORDER BY name").fetchall()
    con.close()
    return render_template("case_detail.html",c=c,timeline=timeline,causes=causes,solutions=solutions,tasks=tasks,
                           decisions=decisions,all_solutions=all_solutions,users=users)

@app.post("/cases/<int:case_id>/cause")
@role_required("مدير النظام","الموارد البشرية","محلل","مدير إدارة")
def add_cause(case_id):
    con=db()
    con.execute("INSERT INTO root_causes(case_id,cause_type,description,severity,created_at) VALUES(?,?,?,?,?)",
                (case_id,request.form["cause_type"],request.form["description"],request.form["severity"],datetime.now().isoformat(timespec="seconds")))
    con.execute("UPDATE cases SET status='تحليل السبب' WHERE id=?",(case_id,))
    con.execute("INSERT INTO case_timeline(case_id,event,details,created_by,created_at) VALUES(?,?,?,?,?)",
                (case_id,"تحليل السبب الجذري",request.form["description"],session["user_id"],datetime.now().isoformat(timespec="seconds")))
    con.commit(); con.close()
    log_action(session["user_id"],"ADD_CAUSE","CASE",case_id,request.form["cause_type"])
    return redirect(url_for("case_detail",case_id=case_id))

@app.post("/cases/<int:case_id>/solution")
@role_required("مدير النظام","الموارد البشرية","محلل","مدير إدارة")
def add_solution(case_id):
    con=db()
    con.execute("""INSERT INTO case_solutions(case_id,solution_id,before_value,target_value,status,created_at)
                   VALUES(?,?,?,?,?,?)""",
                (case_id,request.form["solution_id"],request.form.get("before_value"),request.form.get("target_value"),"مقترح",datetime.now().isoformat(timespec="seconds")))
    con.execute("UPDATE cases SET status='الحلول والإجراءات' WHERE id=?",(case_id,))
    con.execute("INSERT INTO case_timeline(case_id,event,details,created_by,created_at) VALUES(?,?,?,?,?)",
                (case_id,"إضافة حل","تمت إضافة حل مقترح",session["user_id"],datetime.now().isoformat(timespec="seconds")))
    con.commit(); con.close()
    log_action(session["user_id"],"ADD_SOLUTION","CASE",case_id,request.form["solution_id"])
    return redirect(url_for("case_detail",case_id=case_id))

@app.post("/cases/<int:case_id>/task")
@role_required("مدير النظام","الموارد البشرية","مدير إدارة")
def add_task(case_id):
    con=db()
    con.execute("""INSERT INTO tasks(case_id,title,owner_user_id,due_date,priority,status,created_at)
                   VALUES(?,?,?,?,?,'مفتوحة',?)""",
                (case_id,request.form["title"],request.form["owner_user_id"],request.form["due_date"],request.form["priority"],datetime.now().isoformat(timespec="seconds")))
    con.execute("INSERT INTO case_timeline(case_id,event,details,created_by,created_at) VALUES(?,?,?,?,?)",
                (case_id,"إنشاء مهمة",request.form["title"],session["user_id"],datetime.now().isoformat(timespec="seconds")))
    con.commit(); con.close()
    log_action(session["user_id"],"CREATE_TASK","CASE",case_id,request.form["title"])
    return redirect(url_for("case_detail",case_id=case_id))

@app.post("/cases/<int:case_id>/decision")
@role_required("مدير النظام","الموارد البشرية","مدير إدارة")
def add_decision(case_id):
    con=db()
    con.execute("""INSERT INTO decisions(case_id,title,rationale,status,created_by,created_at)
                   VALUES(?,?,?,'بانتظار الاعتماد',?,?)""",
                (case_id,request.form["title"],request.form["rationale"],session["user_id"],datetime.now().isoformat(timespec="seconds")))
    con.execute("INSERT INTO case_timeline(case_id,event,details,created_by,created_at) VALUES(?,?,?,?,?)",
                (case_id,"قرار بانتظار الاعتماد",request.form["title"],session["user_id"],datetime.now().isoformat(timespec="seconds")))
    con.commit(); con.close()
    log_action(session["user_id"],"CREATE_DECISION","CASE",case_id,request.form["title"])
    return redirect(url_for("case_detail",case_id=case_id))

@app.route("/case-decisions")
@login_required
def case_decisions():
    con=db()
    rows=con.execute("""
      SELECT d.*,c.id case_no,p.name problem_name,e.name employee_name,u.name creator_name
      FROM decisions d JOIN cases c ON c.id=d.case_id
      JOIN problems p ON p.id=c.problem_id
      LEFT JOIN employees e ON e.id=c.employee_id
      LEFT JOIN users u ON u.id=d.created_by
      WHERE d.case_id IS NOT NULL
      ORDER BY d.created_at DESC
    """).fetchall()
    con.close()
    return render_template("decisions.html",rows=rows)

@app.post("/decisions/<int:decision_id>/approve")
@role_required("مدير النظام","الموارد البشرية")
def approve_decision(decision_id):
    con=db()
    d=con.execute("SELECT * FROM decisions WHERE id=?",(decision_id,)).fetchone()
    con.execute("UPDATE decisions SET status='معتمد',approved_by=?,approved_at=? WHERE id=?",
                (session["user_id"],datetime.now().isoformat(timespec="seconds"),decision_id))
    con.execute("UPDATE cases SET status='التنفيذ' WHERE id=?",(d["case_id"],))
    con.execute("INSERT INTO case_timeline(case_id,event,details,created_by,created_at) VALUES(?,?,?,?,?)",
                (d["case_id"],"اعتماد القرار",d["title"],session["user_id"],datetime.now().isoformat(timespec="seconds")))
    con.commit(); con.close()
    log_action(session["user_id"],"APPROVE","DECISION",decision_id,d["title"])
    return redirect(url_for("case_decisions"))

@app.route("/tasks")
@login_required
def tasks():
    con=db()
    rows=con.execute("""
      SELECT t.*,c.id case_no,p.name problem_name,e.name employee_name,u.name owner_name
      FROM tasks t JOIN cases c ON c.id=t.case_id JOIN problems p ON p.id=c.problem_id
      LEFT JOIN employees e ON e.id=c.employee_id LEFT JOIN users u ON u.id=t.owner_user_id
      ORDER BY CASE WHEN t.status='مفتوحة' THEN 0 ELSE 1 END, t.due_date
    """).fetchall()
    con.close()
    return render_template("tasks.html",rows=rows)

@app.post("/tasks/<int:task_id>/close")
@login_required
def close_task(task_id):
    con=db()
    t=con.execute("SELECT * FROM tasks WHERE id=?",(task_id,)).fetchone()
    con.execute("UPDATE tasks SET status='مكتملة',completed_at=? WHERE id=?",(datetime.now().isoformat(timespec="seconds"),task_id))
    con.execute("INSERT INTO case_timeline(case_id,event,details,created_by,created_at) VALUES(?,?,?,?,?)",
                (t["case_id"],"إكمال مهمة",t["title"],session["user_id"],datetime.now().isoformat(timespec="seconds")))
    con.commit(); con.close()
    log_action(session["user_id"],"CLOSE_TASK","TASK",task_id,t["title"])
    return redirect(url_for("tasks"))

@app.route("/reports")
@login_required
def reports():
    con=db()
    gender=request.args.get("gender","الكل")
    dept=request.args.get("department","الكل")
    problem=request.args.get("problem","الكل")
    where=["1=1"]; params=[]
    if gender!="الكل":
        where.append("e.gender=?"); params.append(gender)
    if dept!="الكل":
        where.append("d.name=?"); params.append(dept)
    if problem!="الكل":
        where.append("p.name=?"); params.append(problem)
    rows=con.execute(f"""
      SELECT c.*,e.name employee_name,e.gender,d.name department_name,p.name problem_name
      FROM cases c LEFT JOIN employees e ON e.id=c.employee_id
      LEFT JOIN departments d ON d.id=COALESCE(c.department_id,e.department_id)
      JOIN problems p ON p.id=c.problem_id
      WHERE {' AND '.join(where)}
      ORDER BY c.created_at DESC
    """,params).fetchall()
    departments=con.execute("SELECT name FROM departments ORDER BY name").fetchall()
    problems=con.execute("SELECT name FROM problems ORDER BY name").fetchall()
    con.close()
    return render_template("reports.html",rows=rows,departments=departments,problems=problems,
                           gender=gender,dept=dept,problem=problem)

@app.route("/audit")
@role_required("مدير النظام","الموارد البشرية")
def audit():
    con=db()
    rows=con.execute("""
      SELECT a.*,u.name user_name FROM audit_log a LEFT JOIN users u ON u.id=a.user_id
      ORDER BY a.created_at DESC LIMIT 500
    """).fetchall()
    con.close()
    return render_template("audit.html",rows=rows)

@app.route("/import",methods=["GET","POST"])
@role_required("مدير النظام","الموارد البشرية")
def import_data():
    if request.method=="POST":
        f=request.files.get("file")
        if not f:
            flash("اختر ملف Excel.", "danger")
            return redirect(url_for("import_data"))
        try:
            import openpyxl
            wb=openpyxl.load_workbook(f, data_only=True)
            con=db()
            imported=0
            if "الموظفون" in wb.sheetnames:
                ws=wb["الموظفون"]
                headers=[c.value for c in ws[1]]
                idx={h:i for i,h in enumerate(headers)}
                for row in ws.iter_rows(min_row=2,values_only=True):
                    if not row or not row[0]: continue
                    emp_no=str(row[idx.get("رقم الموظف",0)])
                    name=str(row[idx.get("اسم الموظف",1)])
                    dept_name=str(row[idx.get("الإدارة",2)] or "غير محدد")
                    gender=str(row[idx.get("الجنس",-1)] if idx.get("الجنس") is not None else "")
                    job_cat=str(row[idx.get("الفئة الوظيفية",5)] or "")
                    d=con.execute("SELECT id FROM departments WHERE name=?",(dept_name,)).fetchone()
                    if not d:
                        cur=con.execute("INSERT INTO departments(name) VALUES(?)",(dept_name,)); dept_id=cur.lastrowid
                    else: dept_id=d["id"]
                    nationality=str(row[idx.get("الجنسية",-1)] or "") if idx.get("الجنسية") is not None else ""
                    birth_date=row[idx.get("تاريخ الميلاد",-1)] if idx.get("تاريخ الميلاد") is not None else None
                    if birth_date and hasattr(birth_date,"strftime"): birth_date=birth_date.strftime("%Y-%m-%d")
                    elif birth_date: birth_date=str(birth_date)
                    con.execute("""INSERT INTO employees(emp_no,name,department_id,gender,nationality,birth_date,job_category)
                                   VALUES(?,?,?,?,?,?,?)
                                   ON CONFLICT(emp_no) DO UPDATE SET name=excluded.name,department_id=excluded.department_id,
                                   gender=excluded.gender,nationality=excluded.nationality,birth_date=excluded.birth_date,
                                   job_category=excluded.job_category""",
                                (emp_no,name,dept_id,gender,nationality,birth_date,job_cat))
                    imported+=1
            con.commit(); con.close()
            log_action(session["user_id"],"IMPORT","EXCEL","-",f"تم استيراد {imported} موظف")
            flash(f"تم استيراد {imported} سجل بنجاح.", "success")
        except Exception as e:
            flash("تعذر الاستيراد: "+str(e), "danger")
    return render_template("import.html")

@app.route("/quality")
@login_required
def quality():
    con=db()
    avg_resolution=con.execute("""
      SELECT AVG(julianday(COALESCE(closed_at,date('now')))-julianday(substr(created_at,1,10))) v FROM cases
    """).fetchone()["v"] or 0
    reopened=con.execute("SELECT COUNT(*) n FROM cases WHERE reopened_count>0").fetchone()["n"]
    total=con.execute("SELECT COUNT(*) n FROM cases").fetchone()["n"]
    completed_solutions=con.execute("SELECT COUNT(*) n FROM case_solutions WHERE after_value IS NOT NULL").fetchone()["n"]
    successful=con.execute("""SELECT COUNT(*) n FROM case_solutions
                              WHERE after_value IS NOT NULL AND target_value IS NOT NULL
                              AND CAST(after_value AS REAL)>=CAST(target_value AS REAL)""").fetchone()["n"]
    con.close()
    success_rate=(successful/completed_solutions*100) if completed_solutions else 0
    return render_template("quality.html",avg_resolution=round(avg_resolution,1),reopened=reopened,total=total,success_rate=round(success_rate,1))

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8000")), debug=os.environ.get("FLASK_DEBUG")=="1")
