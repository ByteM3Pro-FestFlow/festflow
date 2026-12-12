import SwiftUI

/// Afișul final, același pe ecran și în imaginea trimisă mai departe.
struct RecapPoster: View {
    let recap: FestivalRecap
    let isSampleData: Bool
    private let palette = StoryPalette.electric

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(alignment: .firstTextBaseline) {
                Text(recap.eventName).poster(26, relativeTo: .headline).lineLimit(1).minimumScaleFactor(0.6)
                Spacer()
                if isSampleData { Text("Date demo").font(.caption2.weight(.semibold)) }
            }
            Rectangle().frame(height: 2).padding(.top, Theme.Space.s)

            StackedPoster(lines: recap.profileLines, size: 72)
                .foregroundStyle(palette.accent)
                .padding(.top, 10)

            Spacer(minLength: Theme.Space.m)

            VStack(alignment: .leading, spacing: -4) {
                ForEach(recap.artists.prefix(4)) { entry in
                    Text(entry.artist.name)
                        .poster(44)
                        .lineLimit(1)
                        .minimumScaleFactor(0.4)
                }
            }

            Spacer(minLength: Theme.Space.m)
            Rectangle().frame(height: 2).padding(.bottom, 10)
            HStack(alignment: .top) {
                figure(recap.timeInVenue.durationText, "în Nibiru")
                Spacer()
                if !recap.artists.isEmpty {
                    figure("\(recap.artists.count)", recap.artists.count == 1 ? "artist" : "artiști")
                    Spacer()
                }
                figure("\(recap.nights.count)", recap.nights.count == 1 ? "seară" : "seri")
            }
        }
        .padding(20)
        .foregroundStyle(palette.foreground)
        .background(palette.background)
        .dynamicTypeSize(.large)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(
            "\(recap.eventName). \(recap.profileLines.joined(separator: " ")). \(recap.timeInVenue.spokenDuration) în Nibiru, "
                + (recap.artists.isEmpty ? "" : "\(counted(recap.artists.count, one: "artist", many: "artiști")), ")
                + "\(counted(recap.nights.count, one: "seară", many: "seri"))."
        )
    }

    private func figure(_ value: String, _ label: String) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            Text(value).poster(32, uppercase: false)
            Text(label).font(.footnote.weight(.medium))
        }
    }
}

struct RecapShareButton: View {
    let recap: FestivalRecap
    let isSampleData: Bool
    @State private var image: Image?

    var body: some View {
        ZStack {
            // Locul butonului există din prima, altfel pregătirea imaginii n-ar porni niciodată.
            Color.clear.frame(height: Theme.buttonHeight)
            if let image {
                ShareLink(item: image, preview: SharePreview(recap.eventName, image: image)) {
                    Label("Trimite afișul", systemImage: "square.and.arrow.up")
                        .font(.headline)
                        .foregroundStyle(StoryPalette.night.background)
                        .frame(maxWidth: .infinity, minHeight: Theme.buttonHeight)
                        .background(StoryPalette.night.foreground, in: .rect(cornerRadius: Theme.Radius.control))
                }
                .buttonStyle(PressableStyle())
            }
        }
        .padding(.horizontal, 34)
        .padding(.bottom, Theme.Space.l)
        .task {
            let renderer = ImageRenderer(
                content: RecapPoster(recap: recap, isSampleData: isSampleData)
                    .frame(width: 360, height: 640)
                    .environment(\.locale, .romanian)
            )
            renderer.scale = 3
            image = renderer.uiImage.map(Image.init(uiImage:))
        }
    }
}
