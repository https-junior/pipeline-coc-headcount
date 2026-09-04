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
CLAN_TAG = '%232C8UR0G0L' 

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
# 4. TRANSFORMADORES
# ==========================================
def transformar_dados():
    print("Extraindo e cruzando dados...")
    
    # --- A. Dados Base ---
    dados_cla = fetch_api('')
    if dados_cla is None:
        raise Exception("Não foi possível obter os dados base do clã. Interrompendo pipeline.")
        
    df_base = pd.DataFrame(dados_cla.get('memberList', []))
    df_base = df_base[['name', 'tag', 'role', 'expLevel', 'trophies', 'donations', 'donationsReceived']]
    
    # ----------------------------------------------------
    # Lógica de Taxa de Doação
    # ----------------------------------------------------
    def calcular_taxa(row):
        doacoes = row['donations']
        recebidas = row['donationsReceived']
        
        # 1. Se doou 0 e recebeu 0 = 0%
        if doacoes == 0 and recebidas == 0:
            return 0.0
        
        # 2. Se doou > 0 e recebeu 0 = 100% (Premiando a intenção)
        elif doacoes > 0 and recebidas == 0:
            return 1.0
        
        # 3. Qualquer outro cenário (doou > 0 e recebeu > 0, ou doou 0 e recebeu > 0)
        else:
            return round(doacoes / recebidas, 4) 
            
    df_base['TAXA_DOAÇÃO'] = df_base.apply(calcular_taxa, axis=1)
    # ----------------------------------------------------
    
    # --- B. Dados da Guerra Atual ---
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
    
    # --- C. Dados da Liga de Guerras (CWL) ---
    dados_liga_grupo = fetch_api('/currentwar/leaguegroup')
    
    # Usaremos um dicionário para acumular os ataques de todos os dias da liga
    acumulado_liga = {}
    
    if dados_liga_grupo and dados_liga_grupo.get('state') != 'notInWar':
        # Mapeia todas as tags válidas da temporada
        tags_validas = [tag for rodada in dados_liga_grupo.get('rounds', []) for tag in rodada.get('warTags', []) if tag != '#0']
        tag_original_cla = CLAN_TAG.replace('%23', '#')
        
        for war_tag in tags_validas:
            war_tag_formatada = war_tag.replace('#', '%23')
            url_cwl = f'https://api.clashofclans.com/v1/clanwarleagues/wars/{war_tag_formatada}'
            res_cwl = requests.get(url_cwl, headers=HEADERS)
            
            if res_cwl.status_code == 200:
                dados_cwl = res_cwl.json()
                
                # Verifica se é a guerra do seu clã e se os ataques estão liberados ou já acabaram
                if dados_cwl.get('state') in ['inWar', 'warEnded'] and (dados_cwl.get('clan', {}).get('tag') == tag_original_cla or dados_cwl.get('opponent', {}).get('tag') == tag_original_cla):
                    nosso_cla = dados_cwl['clan'] if dados_cwl['clan']['tag'] == tag_original_cla else dados_cwl['opponent']
                    
                    for membro in nosso_cla.get('members', []):
                        tag_membro = membro.get('tag')
                        ataques = membro.get('attacks', [])
                        
                        # Se o membro ainda não está no dicionário, inicializa
                        if tag_membro not in acumulado_liga:
                            acumulado_liga[tag_membro] = {
                                'tag': tag_membro, 
                                'liga_ataques': 0, 
                                'liga_estrelas': 0,
                                'liga_destruicao_total': 0
                            }
                            
                        # Acumula os stats de todos os dias
                        acumulado_liga[tag_membro]['liga_ataques'] += len(ataques)
                        acumulado_liga[tag_membro]['liga_estrelas'] += sum(atk.get('stars', 0) for atk in ataques)
                        acumulado_liga[tag_membro]['liga_destruicao_total'] += sum(atk.get('destructionPercentage', 0) for atk in ataques)
                    
    # Transforma o dicionário acumulado de volta em uma lista para o Pandas
    lista_liga = list(acumulado_liga.values())
    df_liga = pd.DataFrame(lista_liga)

    # --- D. Dados da Capital ---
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
    
    # --- E. Cruzamento de Dados (Garantindo a Ordem) ---
    df_final = df_base.copy()
    
    # 1. Acopla Guerra
    if not df_guerra.empty:
        df_final = pd.merge(df_final, df_guerra, on='tag', how='left')
    else:
        df_final['guerra_ataques'] = 0
        df_final['guerra_estrelas'] = 0
        df_final['guerra_destruicao_total'] = 0
        
    # 2. Acopla Liga
    if not df_liga.empty:
        df_final = pd.merge(df_final, df_liga, on='tag', how='left')
    else:
        df_final['liga_ataques'] = 0
        df_final['liga_estrelas'] = 0
        df_final['liga_destruicao_total'] = 0
        
    # 3. Acopla Capital
    if not df_capital.empty:
        df_final = pd.merge(df_final, df_capital, on='tag', how='left')
    else:
        df_final['capital_ataques'] = 0
        df_final['capital_ouro'] = 0
        
    df_final.fillna(0, inplace=True)
    
    # --- F. Padronização ---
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
        'liga_ataques': 'ATAQUES_LIGA',
        'liga_estrelas': 'ESTRELAS_LIGA',
        'liga_destruicao_total': 'DESTRUIÇÃO_LIGA',
        'capital_ataques': 'ATAQUES_CAPITAL',          
        'capital_ouro': 'OURO_CAPITAL'                
    })

    df_final['TAG'] = df_final['TAG'].str.upper()
    mapa_cargos = {'leader': 'LÍDER', 'coLeader': 'COLÍDER', 'admin': 'ANCIÃO', 'member': 'MEMBRO'}
    df_final['CARGO'] = df_final['CARGO'].map(mapa_cargos).fillna(df_final['CARGO'])
    
    fuso_br = timezone(timedelta(hours=-3))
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
