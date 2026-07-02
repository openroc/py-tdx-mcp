# -*- coding: utf-8 -*-
import os
import json
import copy

CHECK_INTERVAL = 20
DEFAULT_USERNAME = "test"
DEFAULT_PASSWORD = "test123"
TDXW_PROCESS_NAME = "TdxW"
POWERSHELL_TIMEOUT = 30
WINDOW_ACTIVATE_DELAY = 0.3
LOGIN_OPERATION_DELAY = 0.2
CLOSE_BUTTON_OFFSET_X = -25
CLOSE_BUTTON_OFFSET_Y = 8
USERNAME_INPUT_REL_X = 554
USERNAME_INPUT_REL_Y = 457
PASSWORD_INPUT_REL_X = 554
PASSWORD_INPUT_REL_Y = 412
LOGIN_BUTTON_REL_X = 192
LOGIN_BUTTON_REL_Y = 367
SCAN_LOGIN_WINDOW_NAME = "扫码登录"
LOG_LEVEL = "INFO"
LOG_FILE = None

CONFIG_FILE_PATH = os.path.join(os.path.dirname(__file__), 'config.json')

_config = None


def _ensure_config():
    global _config
    if _config is None:
        _config = {
            'check_interval': CHECK_INTERVAL,
            'username': DEFAULT_USERNAME,
            'password': DEFAULT_PASSWORD,
            'process_name': TDXW_PROCESS_NAME,
            'powershell_timeout': POWERSHELL_TIMEOUT,
            'window_activate_delay': WINDOW_ACTIVATE_DELAY,
            'login_operation_delay': LOGIN_OPERATION_DELAY,
            'close_button_offset_x': CLOSE_BUTTON_OFFSET_X,
            'close_button_offset_y': CLOSE_BUTTON_OFFSET_Y,
            'username_input_rel_x': USERNAME_INPUT_REL_X,
            'username_input_rel_y': USERNAME_INPUT_REL_Y,
            'password_input_rel_x': PASSWORD_INPUT_REL_X,
            'password_input_rel_y': PASSWORD_INPUT_REL_Y,
            'login_button_rel_x': LOGIN_BUTTON_REL_X,
            'login_button_rel_y': LOGIN_BUTTON_REL_Y,
            'scan_login_window_name': SCAN_LOGIN_WINDOW_NAME,
            'log_level': LOG_LEVEL,
            'log_file': LOG_FILE,
        }


def get_config():
    _ensure_config()
    return copy.deepcopy(_config)


def load_config_from_file(path):
    global _config
    _ensure_config()
    if os.path.exists(path):
        try:
            with open(path, 'r', encoding='utf-8') as f:
                file_config = json.load(f)
            _config.update(file_config)
            return True
        except Exception as e:
            print(f"Failed to load config from {path}: {e}")
    return False


def save_config_to_file(path):
    try:
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(get_config(), f, indent=4, ensure_ascii=False)
        return True
    except Exception as e:
        print(f"Failed to save config to {path}: {e}")
        return False


def update_config(**kwargs):
    _ensure_config()
    _config.update(kwargs)


def validate_config():
    config = get_config()
    errors = []

    if config['check_interval'] <= 0:
        errors.append("check_interval must be positive")

    if not config['username']:
        errors.append("username cannot be empty")

    if config['username_input_rel_x'] <= 0:
        errors.append("username_input_rel_x must be positive")
    if config['username_input_rel_y'] <= 0:
        errors.append("username_input_rel_y must be positive")

    if config['password_input_rel_x'] <= 0:
        errors.append("password_input_rel_x must be positive")
    if config['password_input_rel_y'] <= 0:
        errors.append("password_input_rel_y must be positive")

    if config['login_button_rel_x'] <= 0:
        errors.append("login_button_rel_x must be positive")
    if config['login_button_rel_y'] <= 0:
        errors.append("login_button_rel_y must be positive")

    if config['close_button_offset_x'] >= 0:
        errors.append("close_button_offset_x should be negative (offset from right edge)")

    return errors if errors else True
