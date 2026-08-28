import os
import requests
import pandas as pd
import gspread
from datetime import datetime, timezone, timedelta

# ==========================================
# 1. VARIÁVEIS DE CONFIGURAÇÃO
# ==========================================
GCP_JSON_PATH = 'credenciais.json' 
PLANILHA_NOME = 'Planilha CoC HeadCount'
CLAN_TAG = '%232C8UROGOL' 

# Resgatando credenciais do cofre do GitHub
SC_EMAIL = os.environ.get('SUPERCELL_EMAIL')
SC_SENHA = os.environ.get('SUPERCELL_PASSWORD')

HEADERS = {}

# ==========================================
# 2. AUTENTICAÇÃO DINÂMICA
# ==========================================
def obter_token_dinamico():
    print("Autenticando no portal da Supercell...")
    session = requests.Session()
    
    # Faz login usando os segredos do GitHub
    login = session.post("https://developer.clashofclans.com/api/login", json={"email": SC_EMAIL, "password": SC_SENHA})
    if login.status_code != 200:
        raise Exception("Falha no login. Verifique seu email e senha no GitHub Secrets.")
        
    # Descobre o IP do servidor em nuvem
    ip_nuvem = requests.get("https://api.ipify.org").text
    print(f"IP da Nuvem detectado: {ip_nuvem}")
    
    # Limpa chaves antigas geradas pelo bot (limite é 10)
    print("Limpando chaves antigas do bot...")
    chaves = session.post("https://developer.clashofclans.com/api/apikey/list").json()
    for chave in chaves.get("keys", []):
        if chave.get("name") == "GitHub_Automacao":
            session.post("https://developer.clashofclans.com/api/apikey/revoke", json={"id": chave["id"]})
            
    # Cria uma chave fresquinha para o IP atual
    print("Gerando nova chave de acesso...")
    nova_chave = session.post("https://developer.clashofclans.com/api/apikey/create", json={
        "name": "GitHub_Automacao",
        "description": "Gerado dinamicamente pelo pipeline",
        "cidrRanges": [ip_nuvem],
        "scopes": ["clash"]
    }).json()
    
    return nova_chave.get("key", {}).get("key")

# ==========================================
# 3. EXTRAÇÃO
# ==========================================
def fetch_api(endpoint):
    url = f'https://api.clashofclans.com/v1/clans/{CLAN_TAG}{endpoint}'
    response = requests.get(url, headers=HEADERS)
    
    if response.status_code == 200:
        return response.json()
    else:
        print(f"Erro na requisição {endpoint}: {response.status_code}")
        return None

# ==========================================
# 4. TRANSFORMADORES (O 'T' do ETL)
# ==========================================
def transformar_dados():
    print("Extraindo e cruzando dados...")
    
    dados_cla = fetch_api('')
    
    # Trava de segurança para impedir o erro do Pandas (AttributeError)
    if dados_cla is None:
        raise Exception("Não foi possível obter os dados base do clã. Interrompendo pipeline.")
        
    df_base = pd.DataFrame(dados_cla.get('memberList', []))
    df_base = df_base[['name', 'tag', 'role', 'expLevel', 'trophies', 'donations', 'donationsReceived']]
    df_base['TAXA_DOAÇÃO'] = round(df_base['donations'] / df_base['donationsReceived'].replace(0, 1), 2)
    
    dados_guerra = fetch_api('/currentwar')
    lista_guerra = []
    
    if dados_guerra and dados_guerra.get('state') != 'notInWar':
        for membro in dados_guerra.get('clan', {}).get('members', []):
            ataques = membro.get('attacks', [])
            qtd_ataques = len(ataques)
            estrelas = sum(atk.get('stars', 0) for atk in ataques)
            destruicao = sum(atk.get('destructionPercentage', 0) for atk in ataques)
            
            lista_guerra.append({
                'tag': membro.get('tag'), 
                'guerra_ataques': qtd_ataques, 
                'guerra_estrelas': estrelas,
                'guerra_destruicao_total': destruicao
            })
            
    df_guerra = pd.DataFrame(lista_guerra)
    
    dados_capital = fetch_api('/capitalraidseasons?limit=1')
    lista_capital = []
    
    if dados_capital and dados_capital.get('items'):
        for membro in dados_capital['items'][0].get('members', []):
            lista_capital.append({
                'tag': membro.get('tag'), 
                'capital_ataques': membro.get('attacks', 0),
                'capital_ouro': membro.get('capitalResourcesLooted', 0) 
            })
            
    df_capital = pd.DataFrame(lista_capital)
    
    df_final = df_base.copy()
    
    if not df_guerra.empty:
        df_final = pd.merge(df_final, df_guerra, on='tag', how='left')
    else:
        df_final['guerra_ataques'] = 0
        df_final['guerra_estrelas'] = 0
        df_final['guerra_destruicao_total'] = 0
        
    if not df_capital.empty:
        df_final = pd.merge(df_final, df_capital, on='tag', how='left')
    else:
        df_final['capital_ataques'] = 0
        df_final['capital_ouro'] = 0
        
    df_final.fillna(0, inplace=True)
    
    df_final = df_final.rename(columns={
        'name': 'NOME',
        'tag': 'TAG',
        'role': 'CARGO',
        'expLevel': 'NÍVEL',
        'trophies': 'TROFÉUS',
        'donations': 'DOAÇÕES',
        'donationsReceived': 'DOAÇÕES_RECEBIDAS',
        'guerra_ataques': 'ATAQUES_GUERRA',
        'guerra_estrelas': 'ESTRELAS_GUERRA',
        'guerra_destruicao_total': 'DESTRUIÇÃO_GUERRA',
        'capital_ataques': 'ATAQUES_CAPITAL',          
        'capital_ouro': 'OURO_CAPITAL'                
    })

    df_final['TAG'] = df_final['TAG'].str.upper()
    mapa_cargos = {'leader': 'LÍDER', 'coLeader': 'COLÍDER', 'admin': 'ANCIÃO', 'member': 'MEMBRO'}
    df_final['CARGO'] = df_final['CARGO'].map(mapa_cargos).fillna(df_final['CARGO'])
    
    # Configura o fuso horário para UTC-3 (Brasília)
    fuso_br = timezone(timedelta(hours=-3))
    
    # Aplica o fuso no momento da captura
    df_final['DATA_COLETA'] = datetime.now(fuso_br).strftime('%Y-%m-%d %H:%M:%S')

    return df_final

# ==========================================
# 5. CARGA NO SHEETS
# ==========================================
def carregar_no_sheets(df):
    print("Conectando ao Google Sheets...")
    gc = gspread.service_account(filename=GCP_JSON_PATH)
    planilha = gc.open(PLANILHA_NOME)
    aba = planilha.worksheet("DADOS")
    
    valores_existentes = aba.get_all_values()
    linhas_reais = [linha for linha in valores_existentes if any(str(celula).strip() for celula in linha)]
    dados_para_inserir = []
    
    if len(linhas_reais) == 0:
        print("Planilha totalmente vazia detectada. Preparando cabeçalhos...")
        dados_para_inserir.append(df.columns.tolist())
    
    print("Preparando novos registros...")
    dados_para_inserir.extend(df.values.tolist())
    
    print("Enviando carga para o Sheets em lote...")
    aba.append_rows(dados_para_inserir)
    print("Sucesso! Dados consolidados inseridos na aba DADOS com cabeçalhos atualizados.")

# ==========================================
# ORQUESTRAÇÃO
# ==========================================
if __name__ == "__main__":
    # 1. Busca o token dinâmico primeiro
    token = obter_token_dinamico()
    HEADERS['Authorization'] = f'Bearer {token}'
    
    # 2. Roda o pipeline
    df_final = transformar_dados()
    carregar_no_sheets(df_final)
