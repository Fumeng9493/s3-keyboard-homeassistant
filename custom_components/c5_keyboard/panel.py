"""An admin-only configuration panel with independent back and close buttons."""
from pathlib import Path
from homeassistant.components.http import StaticPathConfig
from homeassistant.components.panel_custom import async_register_panel

async def async_setup_panel(hass):
    await hass.http.async_register_static_paths([
        StaticPathConfig('/c5-keyboard-assets',str(Path(__file__).parent/'frontend'),False),
        StaticPathConfig('/c5-keyboard-brand/icon.png',str(Path(__file__).parent/'brand'/'icon.png'),False)
    ])
    await async_register_panel(hass,frontend_url_path='s3-keyboard',
        webcomponent_name='dialtarokeyx1-settings-v21113',sidebar_title='DialtaroKeyX1',
        sidebar_icon='mdi:keyboard',module_url='/c5-keyboard-assets/panel-v21113.js',
        embed_iframe=False,require_admin=True,config_panel_domain='c5_keyboard')
