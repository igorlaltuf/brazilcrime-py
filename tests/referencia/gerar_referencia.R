# Gera os resultados de referência do pacote R para os testes de paridade.
#
# Roda as consultas de consultas.json no pacote R e grava, para cada uma, o
# resultado (<nome>.csv.gz) e os atributos "cobertura" e "notas"
# (<nome>.cobertura.csv.gz, <nome>.notas.csv.gz). Os testes do Python
# (tests/test_paridade.py) rodam as mesmas consultas e comparam.
#
# Rodar de novo sempre que uma regra mudar no pacote R:
#   BRAZILCRIME_R=~/repositorios/BrazilCrime Rscript tests/referencia/gerar_referencia.R
# Sem BRAZILCRIME_R, usa o pacote R instalado.

fonte <- Sys.getenv("BRAZILCRIME_R")
if (nzchar(fonte)) pkgload::load_all(fonte, quiet = TRUE) else library(BrazilCrime)

pasta <- file.path(Sys.getenv("REFERENCIA", "tests/referencia"))
consultas <- jsonlite::fromJSON(file.path(pasta, "consultas.json"),
                                simplifyVector = TRUE, simplifyDataFrame = FALSE)

gravar <- function(x, arquivo) {
  con <- gzfile(file.path(pasta, arquivo), "w", encoding = "UTF-8")
  on.exit(close(con))
  utils::write.csv(as.data.frame(x), con, row.names = FALSE, na = "NA")
}

for (q in consultas) {
  f <- if (q$funcao == "mvi") get_sinesp_vde_mvi else get_sinesp_vde_data
  x <- suppressMessages(suppressWarnings(do.call(f, q$args)))
  stopifnot(!is.null(x))
  gravar(x, paste0(q$nome, ".csv.gz"))
  for (a in c("cobertura", "notas")) {
    arq <- file.path(pasta, paste0(q$nome, ".", a, ".csv.gz"))
    if (!is.null(attr(x, a))) gravar(attr(x, a), basename(arq)) else unlink(arq)
  }
  cat(q$nome, nrow(x), "\n")
}
