from .bug import Bug
from .chipschallenge import ChipsChallenge
from .clobber import Clobber
from .clusterfuss import Clusterfuss
from .flowfree import FlowFree
from .fjords import Fjords
from .hashi import Hashi
from .horses import Horses
from .klotski import Klotski
from .lunarlockout import LunarLockout
from .marble_circuit import MarbleCircuit
from .pancakes import Pancakes
from .snakestale import Snakestale
from .sokobaniq import SokobanIQ
from .sokobanlarge import SokobanLarge
from .stormyseas import StormySeas
from .boop import Boop
from .test import Test
from .rota import Rota
from .neutreeko import Neutreeko
from models import *

game_list = {
    "neutreeko": Neutreeko,
    "boop": Boop,
    "bug": Bug,
    "chipschallenge": ChipsChallenge,
    "clobber": Clobber,
    "clusterfuss": Clusterfuss,
    "flowfree": FlowFree,
    "fjords": Fjords,
    "hashi": Hashi,
    "horses": Horses,    
    "klotski": Klotski,
    "lunarlockout": LunarLockout,
    "marble_circuit": MarbleCircuit,
    "pancakes": Pancakes,
    "snakestale": Snakestale,
    "sokobaniq": SokobanIQ,
    "sokobanlarge": SokobanLarge,
    "stormyseas": StormySeas,
    "test": Test,
    "rota": Rota
}

def validate(game_id: str, variant_id: str) -> bool:
    game = game_list.get(game_id)
    return game is not None and variant_id in game.variants

def get_game(game_id: str, variant_id: str=None) -> Result[Game, str]:
    game = game_list.get(game_id)
    if game is None:
        return Err("Invalid game ID")
    if variant_id is not None and variant_id not in game.variants:
        return Err("Invalid variant ID")
    return Ok(game)
