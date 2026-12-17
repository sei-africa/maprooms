from flask import (
    Blueprint,
    render_template,
    request,
    g,
    abort,
    flash,
    redirect,
    url_for,
    session
)

import json
from functools import wraps
from datetime import datetime as dt
from datetime import timedelta

from app.scripts._global import (
    GLOBAL_CONFIG,
    selected_language
)
from app.scripts.maproom_items import (
    load_maproom_items,
    load_navigation_items,
    load_maproom_page_text,
    _url_args_nav_path
)
from .scripts import *

auth = Blueprint(
    'auth', __name__,
    template_folder = 'templates',
    static_folder = 'static',
    static_url_path = '/static/auth'
)

ROLE_HOME = {
    'datau': 'admin.upload_stations',
    'editmaps': 'admin.edit_maprooms'
}

pyText = auth_message_text()

def render_template_main(error_login):
    mapItems = load_maproom_items(None)
    mapNav = load_navigation_items(None)
    pageText = load_maproom_page_text(None, 'main')
    return render_template(
        'main.html',
        error_login=error_login,
        dataUser=g.dataUser,
        langUser=GLOBAL_CONFIG['language'],
        metInfo=GLOBAL_CONFIG['metInfo'],
        dataInfo=g.dataInfoCoverage,
        mapItems=mapItems,
        mapNav=mapNav,
        pageText=pageText,
        pageType='main',
        urlArgs=_url_args_nav_path(None)
    )

def render_template_user(user_page, dataUser):
    if 'lang_code' in request.args:
        selected_language(request.args['lang_code'])
    page_contorl = page_control_musers()
    mapNav = load_navigation_items([user_page])
    pageText = load_maproom_page_text(
        ['auth', user_page], 'user'
    )
    pageText['user_page'] = user_page
    return render_template(
        f'{user_page}.html',
        dataUser = dataUser,
        langUser=GLOBAL_CONFIG['language'],
        metInfo = GLOBAL_CONFIG['metInfo'],
        dataInfo=g.dataInfoCoverage,
        mapNav=mapNav,
        pageText=pageText,
        pageCtrl = page_contorl,
        dataAccessRoles=DATA_ACCESS_ROLES,
        pageType='user'
    )

def login_required(f):
    @wraps(f)
    def wrap(*args, **kwargs):
        data = session.get('data')
        if session.get('logged_in') is True and data:
            # Recheck the role so an existing session cannot retain revoked access.
            user = getUserData(data['username'])[0]
            if (user.get('uid') == data['uid'] and user['role'] == data['role']
                    and user['expiry'] > dt.today().strftime('%Y-%m-%d')):
                g.current_user = user
                return f(*args, **kwargs)

        session.clear()
        flash(pyText['login0'], 'warning')
        g.dataUser = {'uid': -1}
        return render_template_main(True)

    return wrap

def roles_required(*allowed_roles):
    def decorator(f):
        @login_required
        @wraps(f)
        def wrap(*args, **kwargs):
            role = g.current_user['role']
            if role not in allowed_roles:
                if request.method == 'GET' and role in ROLE_HOME:
                    return redirect(url_for(ROLE_HOME[role]))
                abort(403)
            return f(*args, **kwargs)
        return wrap
    return decorator

@auth.route('/set_languages_user')
def set_languages_user():
    pages = {'user-account': user_account, 'users-management': users_management}
    view = pages.get(request.args.get('user_page'))
    if view is None:
        abort(404)
    return view()

@auth.route('/users_management')
@roles_required('admin')
def users_management():
    date = dt.today()
    date = date + timedelta(days=1)
    date = date.strftime('%Y-%m-%d')
    dataUser = {
        'fullname': '',
        'institution': '',
        'email': '',
        'username': '',
        'password': '',
        'role': 'user',
        'access': 'climatology',
        'expiry': date,
        'extract': ['mapmpoints'],
        'analysis': [],
        'uid': -1
    }

    return render_template_user('users-management', dataUser)

@auth.route('/user_account')
@login_required
def user_account():
    dataUser = g.current_user
    if dataUser['role'] in DATA_ACCESS_ROLES:
        for col in ['multipoints', 'shapefiles', 'geojson']:
            dataUser[col] = getFilesUserData(dataUser['username'], col)

    return render_template_user('user-account', dataUser)

@auth.route('/createUser', methods=['POST'])
@roles_required('admin')
def createUser():
    dataUser = request.get_json()
    try:
        if dataUser['update']:
            out = editUser(dataUser)
        else:
            out = addUser(dataUser)
    except Exception as e:
        out = {'status': -1, 'message': str(e), 'code': 'error'}

    return json.dumps(out)

@auth.route('/deleteUser', methods=['POST'])
@roles_required('admin')
def deleteUser():
    data = request.get_json()
    try:
        out = removeUser(data['uid'])
        return json.dumps(out)
    except Exception as e:
        return json.dumps({'message': str(e), 'code': 'error'})

@auth.route('/getUserList', methods = ['POST'])
@roles_required('admin')
def getUserList():
    try:
        out = getAllUsersList()
        date = dt.today()
        date = date.strftime('%Y-%m-%d')
        return json.dumps({'status': 0, 'data': out, 'date': date})
    except Exception as e:
        return json.dumps({'status': -1, 'message': str(e)})

@auth.route('/getUserInfo')
@roles_required('admin')
def getUserInfo():
    username = request.args.get('username')
    try:
        user = getUserData(username)[0]
        if user['fullname'] == 'null':
            msg = f'{pyText['login4']}: {username}'
            return json.dumps({'status': -1, 'message': msg})
        else:
            return json.dumps({'status': 0, 'data': user})
    except Exception as e:
        return json.dumps({'status': -1, 'message': str(e)})

@auth.route('/login', methods = ['POST'])
def loginUser():
    username = request.form['username']
    password = request.form['password']
    # remember = True if request.form.get('remember') else False
    session['logged_in'] = False
    session.pop('data', None)
    g.dataUser = {'uid': -1}
    try:
        ret = loginProc(username, password)

        if ret['status'] == -1:
            flash(ret['message'], 'error')
            return render_template_main(True)
        else:
            flash(pyText['login1'], 'success')
            dataUser = ret['data']
            session['logged_in'] = True
            session['data'] = {
                'username': dataUser['username'],
                'expiry': dataUser['expiry'],
                'role': dataUser['role'],
                'access': dataUser['access'],
                'extract': dataUser['extract'],
                'analysis': dataUser['analysis'],
                'uid': dataUser['uid'],
                'api_key': dataUser.get('api_key')
            }
            g.dataUser = session['data']
            home = ROLE_HOME.get(dataUser['role'])
            if home:
                return redirect(url_for(home))
            return render_template_main(False)
    except Exception as e:
        flash(str(e), 'error')
        return render_template_main(True)

@auth.route('/logout')
@login_required
def logoutUser():
    session['logged_in'] = False
    session.pop('data', None)
    session.clear()
    g.dataUser = {'uid': -1}
    flash(pyText['login2'], 'success')
    return render_template_main(False)

@auth.route('/new_api_key')
@roles_required(*DATA_ACCESS_ROLES)
def new_api_key():
    pyobj = sql_generateAPIKey(g.current_user['username'])
    return json.dumps(pyobj)

@auth.route('/change_password', methods = ['POST'])
@login_required
def change_password():
    user = request.get_json()
    user['username'] = g.current_user['username']
    pyobj = changePassword(user)
    return json.dumps(pyobj)

@auth.route('/forgot_password')
def forgot_password():
    g.dataUser = {'uid': -1}
    flash(pyText['login3'], 'success')
    return render_template_main(False)

@auth.route('/upload_user_files', methods = ['POST'])
@roles_required(*DATA_ACCESS_ROLES)
def upload_user_files():
    username = session['data']['username']
    colname = request.form['colname']
    if colname == 'shapefiles':
        userfiles = request.files.getlist('filesUser')
    else:
        userfiles = request.files['filesUser']

    shp = colname == 'shapefiles'
    pyobj = saveUserUploadedFile(username, userfiles, colname, shp)
    return json.dumps(pyobj)

@auth.route('/delete_user_files')
@roles_required(*DATA_ACCESS_ROLES)
def delete_user_files():
    username = session['data']['username']
    userfile = request.args.get("file")
    colname = request.args.get("colname")
    shp = colname == 'shapefiles'
    pyobj = deleteUserSavedFile(username, userfile, colname, shp)
    return json.dumps(pyobj)
